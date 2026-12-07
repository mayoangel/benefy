import { supabase } from './supabase';

export async function startGoogleSignIn(loginPath: string) {
  const callback = new URL(loginPath, window.location.origin);
  callback.searchParams.set('google', '1');
  const { error } = await supabase.auth.signInWithOAuth({
    provider: 'google',
    options: { redirectTo: callback.href },
  });
  if (error) throw error;
}
