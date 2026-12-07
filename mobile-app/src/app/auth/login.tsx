import { useState } from 'react';
import { Link } from 'expo-router';
import {
  ActivityIndicator,
  Image,
  KeyboardAvoidingView,
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  View,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { responsiveStyles, useWideLayout } from '../../components/responsive';

import { colors } from '../../constants/theme';
import { supabase } from '../../lib/supabase';
import { useGoogleSignIn } from '../../auth/useGoogleSignIn';
import { GoogleSignInButton } from '../../components/GoogleSignInButton';

export default function LoginScreen() {
  const wide = useWideLayout();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [loading, setLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const { googleBusy, signInWithGoogle } = useGoogleSignIn(setErrorMsg);

  const handleLogin = async () => {
    setErrorMsg(null);
    const cleanEmail = email.trim().toLowerCase();

    if (!cleanEmail || !password) {
      setErrorMsg('Ingresa tu correo electrónico y contraseña.');
      return;
    }

    setLoading(true);
    try {
      const { error } = await supabase.auth.signInWithPassword({
        email: cleanEmail,
        password,
      });

      if (error) {
        if (error.message.includes('Invalid login credentials')) {
          setErrorMsg('Correo o contraseña incorrectos.');
        } else if (error.message.includes('Email not confirmed')) {
          setErrorMsg('Debes confirmar tu correo antes de iniciar sesión.');
        } else {
          setErrorMsg(error.message);
        }
        return;
      }

    } catch {
      setErrorMsg('Error de conexión. Verifica tu internet e intenta de nuevo.');
    } finally {
      setLoading(false);
    }
  };

  return (
    <SafeAreaView style={styles.safeArea}>
      <KeyboardAvoidingView behavior="padding" style={styles.flex}>
        <ScrollView
          contentContainerStyle={[styles.container, wide && responsiveStyles.authForm, wide && responsiveStyles.centeredAuthForm]}
          keyboardDismissMode="on-drag"
          keyboardShouldPersistTaps="handled"
          showsVerticalScrollIndicator={false}
        >
          {/* Marca Benefy */}
          <View style={[styles.brandHeader, responsiveStyles.centeredAuthBrand]}>
            <Image
                source={require('../../../assets/LogoR.png')}
                style={styles.logoImage}
            />
            <Text style={styles.logoText}>Benefy</Text>
          </View>

          <Text style={[styles.title, responsiveStyles.centeredText]}>Bienvenido de nuevo</Text>
          <Text style={[styles.subtitle, responsiveStyles.centeredText]}>
            Inicia sesión para acumular puntos, sellos y canjear tus recompensas.
          </Text>

          {errorMsg ? (
            <View style={styles.errorBox}>
              <Text style={styles.errorText}>{errorMsg}</Text>
            </View>
          ) : null}

          <View style={styles.card}>
            <Text style={styles.label}>Correo electrónico</Text>
            <TextInput
              autoCapitalize="none"
              autoComplete="email"
              keyboardType="email-address"
              placeholder="ejemplo@correo.com"
              placeholderTextColor={colors.muted}
              style={styles.input}
              value={email}
              onChangeText={setEmail}
            />

            <View style={styles.passwordHeader}>
              <Text style={styles.label}>Contraseña</Text>
              <Link href="/auth/forgot-password" asChild>
                <Pressable hitSlop={8}>
                  <Text style={styles.forgotLink}>¿Olvidaste tu contraseña?</Text>
                </Pressable>
              </Link>
            </View>

            <View style={styles.passwordWrapper}>
              <TextInput
                autoCapitalize="none"
                autoComplete="password"
                placeholder="••••••••"
                placeholderTextColor={colors.muted}
                secureTextEntry={!showPassword}
                style={[styles.input, styles.passwordInput]}
                value={password}
                onChangeText={setPassword}
              />
              <Pressable
                onPress={() => setShowPassword((prev) => !prev)}
                style={styles.eyeButton}
                hitSlop={8}
              >
                <Text style={styles.eyeText}>{showPassword ? 'Ocultar' : 'Ver'}</Text>
              </Pressable>
            </View>

            <Pressable
              disabled={loading || googleBusy}
              onPress={handleLogin}
              style={({ pressed }) => [
                styles.primaryButton,
                (pressed || loading) && styles.buttonDisabled,
              ]}
            >
              {loading ? (
                <ActivityIndicator color={colors.surface} />
              ) : (
                <Text style={styles.primaryButtonText}>Iniciar sesión</Text>
              )}
            </Pressable>
            <GoogleSignInButton busy={googleBusy} disabled={loading} onPress={signInWithGoogle} />
          </View>

          <View style={styles.footerRow}>
            <Text style={styles.footerText}>¿Aún no tienes cuenta? </Text>
            <Link href="/auth/register" asChild>
              <Pressable hitSlop={8}>
                <Text style={styles.footerLink}>Regístrate aquí</Text>
              </Pressable>
            </Link>
          </View>
        </ScrollView>
      </KeyboardAvoidingView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  safeArea: { flex: 1, backgroundColor: colors.background },
  flex: { flex: 1 },
  container: { flexGrow: 1, justifyContent: 'center', paddingHorizontal: 24, paddingVertical: 28 },
  brandHeader: { flexDirection: 'row', alignItems: 'center', marginBottom: 24, gap: 10 },
  logoImage: {
    width: 58,
    height: 40,
    borderRadius: 10,
    resizeMode: 'contain',
  },
  logoText: {
    color: colors.brandDark,
    fontSize: 22,
    fontWeight: '800',
    letterSpacing: -0.4,
  },
  title: { color: colors.ink, fontSize: 28, fontWeight: '800', letterSpacing: -0.6, lineHeight: 34 },
  subtitle: { color: colors.muted, fontSize: 14, lineHeight: 20, marginTop: 6, marginBottom: 20 },
  errorBox: {
    backgroundColor: colors.dangerBg,
    borderRadius: 14,
    padding: 12,
    marginBottom: 16,
    borderWidth: 1,
    borderColor: '#FAD1D2',
  },
  errorText: { color: colors.danger, fontSize: 13, fontWeight: '600' },
  card: {
    backgroundColor: colors.surface,
    borderRadius: 22,
    padding: 20,
    borderWidth: 1,
    borderColor: colors.line,
  },
  label: { color: colors.ink, fontSize: 12, fontWeight: '700', marginBottom: 6, letterSpacing: 0.1 },
  input: {
    backgroundColor: colors.background,
    borderRadius: 14,
    paddingHorizontal: 14,
    paddingVertical: 14,
    fontSize: 15,
    color: colors.ink,
    borderWidth: 1,
    borderColor: colors.line,
    marginBottom: 16,
  },
  passwordHeader: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    marginBottom: 6,
  },
  forgotLink: { color: colors.brandDark, fontSize: 12, fontWeight: '700' },
  passwordWrapper: { position: 'relative', justifyContent: 'center', marginBottom: 8 },
  passwordInput: { paddingRight: 72, marginBottom: 0 },
  eyeButton: { position: 'absolute', right: 16 },
  eyeText: { color: colors.brandDark, fontSize: 12, fontWeight: '800' },
  primaryButton: {
    backgroundColor: colors.brand,
    borderRadius: 16,
    paddingVertical: 16,
    alignItems: 'center',
    marginTop: 14,
  },
  buttonDisabled: { opacity: 0.72 },
  primaryButtonText: { color: colors.surface, fontSize: 15, fontWeight: '800' },
  footerRow: { flexDirection: 'row', justifyContent: 'center', marginTop: 24 },
  footerText: { color: colors.muted, fontSize: 14 },
  footerLink: { color: colors.brandDark, fontSize: 14, fontWeight: '800' },
});
