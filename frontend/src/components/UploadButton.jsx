import { Upload } from 'lucide-react'
import { useRef } from 'react'
import { uploadFiles } from '../library.js'

export default function UploadButton({ children, onUpload }) {
  const input = useRef(null)
  return (
    <>
      <button className="button" onClick={() => input.current.click()}>
        <Upload aria-hidden="true" /> {children}
      </button>
      <input
        ref={input}
        type="file"
        accept=".pdf,.txt"
        multiple
        hidden
        aria-label="Choose files"
        onChange={(event) => {
          const files = [...event.target.files]
          event.target.value = '' // so that the same file can be chosen again
          if (!files.length) return
          uploadFiles(files)
          onUpload?.()
        }}
      />
    </>
  )
}
