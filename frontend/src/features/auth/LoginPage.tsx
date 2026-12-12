import { zodResolver } from '@hookform/resolvers/zod'
import { useForm } from 'react-hook-form'
import { Navigate, useNavigate } from 'react-router-dom'
import { toast } from 'sonner'
import { z } from 'zod'
import { api, errorMessage } from '@/api/client'
import type { Usuario } from '@/api/types'
import { Button, Field } from '@/components/ui'
import { useAuth } from '@/stores/auth'

const schema = z.object({
  username: z.string().min(1, 'Ingrese su usuario'),
  password: z.string().min(1, 'Ingrese su contraseña'),
})
type Form = z.infer<typeof schema>

export function LoginPage() {
  const { accessToken, setTokens, setUser } = useAuth()
  const navigate = useNavigate()
  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<Form>({ resolver: zodResolver(schema) })

  if (accessToken) return <Navigate to="/" replace />

  const onSubmit = async (values: Form) => {
    try {
      const { data } = await api.post('/auth/login', values)
      setTokens(data.access_token, data.refresh_token)
      const me = await api.get<Usuario>('/auth/me')
      setUser(me.data)
      navigate('/', { replace: true })
    } catch (e) {
      toast.error(errorMessage(e))
    }
  }

  return (
    <div className="flex min-h-full items-center justify-center bg-brand-900 p-4">
      <div className="w-full max-w-sm">
        <div className="mb-6 text-center text-white">
          <div className="text-2xl font-bold tracking-tight">CrediDiario</div>
          <div className="text-sm text-brand-100/70">Sistema de créditos diarios</div>
        </div>
        <form onSubmit={handleSubmit(onSubmit)} className="card space-y-4 p-6">
          <Field label="Usuario" error={errors.username?.message}>
            <input className="input" autoComplete="username" autoFocus {...register('username')} />
          </Field>
          <Field label="Contraseña" error={errors.password?.message}>
            <input className="input" type="password" autoComplete="current-password" {...register('password')} />
          </Field>
          <Button type="submit" className="w-full" loading={isSubmitting}>
            Ingresar
          </Button>
        </form>
      </div>
    </div>
  )
}
