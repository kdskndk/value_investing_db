import { sendMagicLink } from './actions'

const ERRORS: Record<string, string> = {
  missing: 'Enter your email address.',
  rate: 'Too many attempts. Wait a minute and try again.',
  link: 'That sign-in link is invalid or has expired. Request a new one.',
}

export default async function LoginPage({ searchParams }: { searchParams: Promise<Record<string, string>> }) {
  const sp = await searchParams
  return (
    <main className="login">
      <h1>Stock screen</h1>
      {sp.sent ? (
        <p className="note">If that address has access, a sign-in link is on its way. Open it in this browser.</p>
      ) : (
        <form action={sendMagicLink}>
          <label htmlFor="email">Email</label>
          <input id="email" name="email" type="email" autoComplete="email" required />
          <button type="submit">Send sign-in link</button>
          {sp.error && <p className="error">{ERRORS[sp.error] ?? 'Something went wrong.'}</p>}
        </form>
      )}
    </main>
  )
}
