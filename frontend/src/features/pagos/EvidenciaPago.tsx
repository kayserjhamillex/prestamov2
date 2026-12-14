import { useEffect, useState } from 'react'
import { Button, Field } from '@/components/ui'

const FORMATOS = ['image/jpeg', 'image/png', 'image/webp']
const MAX_BYTES = 5 * 1024 * 1024

export function leerEvidencia(file: File | null): Promise<string | undefined> {
  if (!file) return Promise.resolve(undefined)
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => resolve(String(reader.result).split(',')[1])
    reader.onerror = reader.onabort = () => reject(new Error('No se pudo leer la evidencia. Vuelva a elegir la imagen.'))
    reader.readAsDataURL(file)
  })
}

export function EvidenciaPago({ file, onChange, disabled }: {
  file: File | null
  onChange: (file: File | null) => void
  disabled: boolean
}) {
  const [error, setError] = useState('')
  const [preview, setPreview] = useState<string>()
  useEffect(() => {
    setError('')
    if (!file) {
      setPreview(undefined)
      return
    }
    const url = URL.createObjectURL(file)
    setPreview(url)
    return () => URL.revokeObjectURL(url)
  }, [file])

  return (
    <div className="space-y-2">
      <Field label="Evidencia del cobro (opcional)" hint="Una imagen JPG, PNG o WEBP de hasta 5 MB." error={error}>
        <input
          type="file"
          aria-label="Evidencia del cobro (opcional)"
          className="input"
          accept=".jpg,.jpeg,.png,.webp"
          disabled={disabled}
          onChange={(event) => {
            const selected = event.currentTarget.files?.[0]
            event.currentTarget.value = ''
            if (!selected) return
            if (selected.type && !FORMATOS.includes(selected.type)) {
              setError('Elija una imagen JPG, PNG o WEBP.')
              return
            }
            if (selected.size > MAX_BYTES) {
              setError('La imagen supera 5 MB.')
              return
            }
            setError('')
            onChange(selected)
          }}
        />
      </Field>
      {file && (
        <div className="flex items-center gap-3 rounded-md border border-stone-200 p-2">
          {preview && <img src={preview} alt="Vista previa de la evidencia" className="size-12 rounded object-cover" />}
          <span className="min-w-0 flex-1 truncate text-sm text-stone-600">{file.name}</span>
          <Button size="sm" variant="ghost" disabled={disabled} onClick={() => onChange(null)}>Quitar imagen</Button>
        </div>
      )}
    </div>
  )
}
