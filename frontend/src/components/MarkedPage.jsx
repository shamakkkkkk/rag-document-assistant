/** The picture on the first page: a page of the sample handbook, marked where the answer comes from. */
function Pen() {
  return (
    <svg className="pen" viewBox="0 0 300 44" aria-hidden="true">
      <path className="pen-tip" d="M0 27 15 12h15v20H4z" />
      <path className="pen-collar" d="M28 8h22l16-5v38l-16-5H28z" />
      <rect className="pen-body" x="64" y="1" width="176" height="42" rx="5" />
      <rect className="pen-cap" x="238" y="1" width="62" height="42" rx="7" />
      <rect className="pen-shine" x="70" y="7" width="222" height="6" rx="3" />
    </svg>
  )
}

export default function MarkedPage() {
  return (
    <div
      className="picture"
      role="img"
      aria-label="A page of a handbook with two marked sentences, and an answer that refers to both of them."
    >
      <div className="sheet">
        <h2>Annual leave</h2>
        <p>
          <mark className="marker-1">You receive 27 days of paid annual leave a year, plus public holidays.</mark> After
          four full years with us you receive one extra day for each further year, up to a maximum of 32 days.
        </p>
        <p>
          Book leave in the staff calendar. For more than five days in a row, book at least four weeks ahead. You can
          carry over up to five unused days, and you must use them by 31 March of the next year.
        </p>
        <h2>Sick leave</h2>
        <p>
          If you are ill, tell your manager before 10:00 on the first day. You can self-certify for up to seven calendar
          days. From the eighth day we need a note from a doctor.
        </p>
        <p>
          We pay full salary for the first eight weeks of sickness in any twelve-month period, and half salary for the
          following eight weeks.
        </p>
        <h2>Family leave</h2>
        <p>
          <mark className="marker-2">
            Primary carers receive 20 weeks of parental leave at full pay after a birth or adoption.
            <Pen />
          </mark>{' '}
          Secondary carers receive six weeks at full pay, which can be split into two blocks during the first year.
        </p>
      </div>
      <div className="sample-answer">
        <p>How much vacation and parental leave do I get?</p>
        <p>
          You get 27 days of paid annual leave a year, plus public holidays.{' '}
          <span className="citation marker-1">1</span> Primary carers also receive 20 weeks of parental leave at full
          pay. <span className="citation marker-2">2</span>
        </p>
      </div>
    </div>
  )
}
