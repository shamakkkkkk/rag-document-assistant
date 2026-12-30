/** A file name with a marker stroke that moves along as the file is read. */
export default function Reading({ doc }) {
  return (
    <span className="being-read" style={{ '--progress': `${doc.progress}%` }}>
      {doc.filename}
    </span>
  )
}
