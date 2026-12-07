import 'react-native-url-polyfill/auto';
import AsyncStorage from '@react-native-async-storage/async-storage';
import { createClient } from '@supabase/supabase-js';
import * as ExpoCrypto from 'expo-crypto';
import { Platform } from 'react-native';

// Supabase uses Web Crypto to generate and hash the PKCE verifier.
if (Platform.OS !== 'web') {
  globalThis.crypto ??= {};
  globalThis.crypto.getRandomValues ??= ExpoCrypto.getRandomValues;
  globalThis.crypto.subtle ??= {};
  globalThis.crypto.subtle.digest ??= (algorithm, data) => ExpoCrypto.digest(algorithm, data);
}

const supabaseUrl = process.env.EXPO_PUBLIC_SUPABASE_URL;
const publishableKey = process.env.EXPO_PUBLIC_SUPABASE_PUBLISHABLE_KEY;

if (!supabaseUrl || !publishableKey) {
  throw new Error(
    'Faltan EXPO_PUBLIC_SUPABASE_URL o EXPO_PUBLIC_SUPABASE_PUBLISHABLE_KEY.',
  );
}

export const supabase = createClient(supabaseUrl, publishableKey, {
  auth: {
    storage: AsyncStorage,
    persistSession: true,
    autoRefreshToken: true,
    detectSessionInUrl: Platform.OS === 'web',
    flowType: 'pkce',
  },
});
