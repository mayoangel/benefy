import { useRef, useState } from 'react';
import { Platform } from 'react-native';
import * as WebBrowser from 'expo-web-browser';
import { supabase } from '../lib/supabase';

export function useGoogleSignIn(setError: (message: string | null) => void) {
  const inProgress = useRef(false);
  const [googleBusy, setGoogleBusy] = useState(false);

  async function signInWithGoogle() {
    if (inProgress.current) return;
    inProgress.current = true;
    setGoogleBusy(true);
    setError(null);

    try {
      const isWeb = Platform.OS === 'web';
      const redirectTo = isWeb ? new URL('/auth/login', window.location.origin).href : 'benefy://auth/login';
      const { data, error } = await supabase.auth.signInWithOAuth({
        provider: 'google',
        options: { redirectTo, skipBrowserRedirect: !isWeb },
      });
      if (error) throw error;
      if (isWeb) return;
      if (!data.url) throw new Error('Falta la URL de autorización.');

      const result = await WebBrowser.openAuthSessionAsync(data.url, redirectTo);
      if (result.type !== 'success') return;

      const code = new URL(result.url).searchParams.get('code');
      if (!code) throw new Error('Falta el código de autorización.');
      const { error: sessionError } = await supabase.auth.exchangeCodeForSession(code);
      if (sessionError) throw sessionError;
    } catch {
      setError('No se pudo continuar con Google. Intenta de nuevo.');
    } finally {
      inProgress.current = false;
      setGoogleBusy(false);
    }
  }

  return { googleBusy, signInWithGoogle };
}
