'use server'

import { headers } from 'next/headers'
import { redirect } from 'next/navigation'
import { createClient } from '@/lib/supabase/server'

export async function sendMagicLink(formData: FormData) {
  const email = String(formData.get('email') ?? '').trim()
  if (!email) redirect('/login?error=missing')

  const h = await headers()
  const origin = h.get('origin') ?? `https://${h.get('host')}`
  const supabase = await createClient()
  const { error } = await supabase.auth.signInWithOtp({
    email,
    // Only existing users can sign in; new accounts are never created from this form.
    options: { shouldCreateUser: false, emailRedirectTo: `${origin}/auth/confirm` },
  })
  if (error && error.status === 429) redirect('/login?error=rate')
  // Same answer whether or not the address has an account, so the form
  // does not reveal who is allowed in.
  redirect('/login?sent=1')
}
