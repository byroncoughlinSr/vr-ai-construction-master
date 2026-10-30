import { describe, it, expect, vi, beforeEach } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { Quasar } from 'quasar'
import { AxiosError, AxiosHeaders } from 'axios'
import SignInView from '../SignInView.vue'

const post = vi.fn()
const push = vi.fn()
const notify = vi.fn()

vi.mock('src/services/api', () => ({
  apiClient: { post: (...args: unknown[]) => post(...args) }
}))
vi.mock('quasar', async original => ({
  ...(await original<typeof import('quasar')>()),
  useQuasar: () => ({ notify })
}))
vi.mock('vue-router', () => ({
  useRouter: () => ({ push }),
  useRoute: () => ({ query: { redirect: '/crm' } })
}))

const httpError = (status: number, detail: string) => new AxiosError('failed', String(status), undefined, undefined, {
  status, statusText: '', headers: {}, config: { headers: new AxiosHeaders() }, data: { detail }
})

const mountView = () => mount(SignInView, {
  global: {
    plugins: [Quasar],
    stubs: { QPage: { template: '<div><slot /></div>' }, RouterLink: { template: '<a><slot /></a>' } }
  }
})

async function logIn(wrapper: ReturnType<typeof mountView>) {
  await wrapper.find('input[name="email"]').setValue('ada@example.com')
  await wrapper.find('input[name="pass"]').setValue('secret123')
  await wrapper.find('[data-test="login-btn"]').trigger('click')
  await flushPromises()
}

describe('SignInView', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    post.mockReset(); push.mockReset(); notify.mockReset()
  })

  it('signs in and goes on to the page that asked for it', async () => {
    post.mockResolvedValue({ token: 't', user: { id: 1, name: 'Ada', email: 'ada@example.com' } })
    const wrapper = mountView()
    expect(wrapper.text()).toContain('Welcome back!')
    expect(wrapper.text()).toContain('New user?')
    expect(wrapper.text()).toContain('Forgot password?')
    await logIn(wrapper)
    expect(post).toHaveBeenCalledWith('/auth/signin', { email: 'ada@example.com', password: 'secret123' })
    expect(push).toHaveBeenCalledWith('/crm')
  })

  it('tells an unconfirmed user to check their email', async () => {
    post.mockRejectedValue(httpError(403, 'invalid confirmed / Cannot login until confirmed'))
    await logIn(mountView())
    expect(push).not.toHaveBeenCalled()
    expect(JSON.stringify(notify.mock.calls)).toContain('Check your email for confirmation link')
  })
})
