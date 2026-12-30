import pytest

from app.services.citations import AnswerStream, find_quotes, terms

HOURS = "Core hours are 10:00 to 15:00. There are no core hours on Fridays."
TRAVEL = "Meals abroad £45 a day\nHotel £140 a night, or £180 in London\nTravel by train in standard class."
PAY = "Salaries are paid on the 25th. We do not pay individual bonuses. Instead, 8% of the profit is shared."
PASSAGES = [HOURS, TRAVEL, PAY]


def run(reply, passages=PASSAGES, question="", size=3):
    """Feed the reply in small pieces. Returns the stream and the pieces that were released."""
    stream = AnswerStream(passages, question)
    shown = [stream.feed(reply[i : i + size]) for i in range(0, len(reply), size)]
    shown.append(stream.finish())
    return stream, "".join(shown)


def test_wrong_passage_number_is_corrected():
    # Real output of llama3.2: the answer is right, the number points to the wrong passage.
    stream, shown = run("The hotel limit in London is £180 a night. [3]")
    assert stream.cited == [1]
    assert stream.text == shown == "The hotel limit in London is £180 a night. [1]"
    assert [TRAVEL[a:b] for a, b in stream.quotes(1, TRAVEL)] == ["Hotel £140 a night, or £180 in London"]


def test_right_passage_number_is_kept_and_renumbered_by_appearance():
    stream, _ = run("Salaries are paid on the 25th [3]. Core hours are 10:00 to 15:00 [1]. Bonuses are not paid [3].")
    assert stream.cited == [2, 0]
    assert (
        stream.text == "Salaries are paid on the 25th [1]. Core hours are 10:00 to 15:00 [2]. Bonuses are not paid [1]."
    )


@pytest.mark.parametrize("size", [1, 2, 5, 1000])
def test_result_does_not_depend_on_how_the_text_arrives(size):
    reply = "Core hours are 10:00 to 15:00 [1, 2]. Hotels cost up to £140 a night [passage 2]."
    stream, shown = run(reply, size=size)
    assert shown == "Core hours are 10:00 to 15:00 [1]. Hotels cost up to £140 a night [2]."
    assert stream.cited == [0, 1]


def test_one_number_behind_sentences_from_two_passages_is_split():
    # Typical for llama3.2: everything it says gets a single number at the end.
    reply = (
        "Salaries are paid on the 25th. Core hours are 10:00 to 15:00. Not on Fridays. We share 8% of the profit. [3]"
    )
    stream, shown = run(reply)
    assert stream.cited == [2, 0]
    assert stream.text == (
        "Salaries are paid on the 25th. [1] Core hours are 10:00 to 15:00. Not on Fridays. [2] "
        "We share 8% of the profit. [1]"
    )
    assert shown == reply.replace("[3]", "[1]")  # the number in the middle comes with the complete answer
    assert [HOURS[a:b] for a, b in stream.quotes(0, HOURS)] == [
        "Core hours are 10:00 to 15:00.",
        "There are no core hours on Fridays.",
    ]


def test_answers_in_another_language_keep_the_hint():
    stream, _ = run("Рабочие часы в офисе с утра до обеда [1].")
    assert stream.cited == [0]


@pytest.mark.parametrize(
    "reply", ["NOT_FOUND", " not_found. ".upper(), "`NOT_FOUND`", "The passages don't say. NOT_FOUND"]
)
def test_refusals_are_never_shown(reply):
    stream, shown = run(reply)
    assert stream.not_found
    assert "NOT" not in shown


def test_partial_refusal_keeps_the_part_that_was_found():
    stream, _ = run("Hotels cost up to £140 a night [2]. The price of flights is NOT_FOUND")
    assert not stream.not_found
    assert stream.text == "Hotels cost up to £140 a night [1]. The price of flights is not stated in your documents"


def test_one_digit_answer_is_an_answer():
    stream, _ = run("7 [1]", ["The team has 7 people."], "How many people are in the team?")
    assert stream.has_content
    assert stream.text == "7 [1]"


def test_bare_numbers_are_no_content():
    stream, shown = run("[1][2]")
    assert not stream.has_content
    assert shown == ""


def test_brackets_that_are_not_citations_stay():
    stream, _ = run("Read `args[0]` and `args[1]`, see [42] and [note].")
    assert stream.text == "Read `args[0]` and `args[1]`, see [42] and [note]."
    assert stream.cited == []


def test_missing_citations_are_added_per_line():
    stream, _ = run("The rules are:\n- Hotel in London: £180 a night\n- Core hours are 10:00 to 15:00\n- Dogs may fly")
    assert stream.text.split("\n") == [
        "The rules are:",
        "- Hotel in London: £180 a night [1]",
        "- Core hours are 10:00 to 15:00 [2]",
        "- Dogs may fly",
    ]


def test_tables_are_not_broken_by_numbers():
    table = "| Cost of a night | Limit per night |\n|---|---|\n| Hotel in London | £180 a night |"
    stream, _ = run(table)
    assert stream.text == table


def test_repeated_and_separate_citations_are_tidied():
    stream, _ = run("Hotels cost up to £140 a night.\n\n[2] [2]")
    assert stream.text == "Hotels cost up to £140 a night. [1]"


def test_a_sentence_that_combines_two_facts_marks_both():
    combined = "You can fly abroad for £45 a day on meals, and hotels cost up to £140 a night, or £180 in London."
    assert [TRAVEL[a:b] for a, b in find_quotes([combined], TRAVEL)] == [
        "Meals abroad £45 a day",
        "Hotel £140 a night, or £180 in London",
    ]


def test_numbers_of_a_list_are_no_facts():
    steps = "Descaling\n1. Remove the water filter.\n2. Mix 100 ml of descaler with water.\n3. Press the button."
    stream, _ = run("1. Mix 100 ml of descaler with water. [1]\n2. Press the button. [1]", [steps, HOURS])
    assert [steps[a:b] for a, b in stream.quotes(0, steps)] == [
        "2. Mix 100 ml of descaler with water.",
        "3. Press the button.",
    ]


def test_quotes_only_mark_sentences_that_match():
    assert find_quotes(["Penguins live in Antarctica"], HOURS) == []
    assert [PAY[a:b] for a, b in find_quotes(["No bonuses, but 8% of the profit is shared"], PAY)] == [
        "Instead, 8% of the profit is shared."
    ]


def test_terms_match_inflected_words_and_part_numbers():
    assert terms("отпуска") & terms("отпуск")
    assert terms("Part MM2-133 costs £1,200") == {"part", "mm2-133", "costs", "1200"}
