import { useState } from 'react';
import { Link, useRouter } from 'expo-router';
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

export default function RegisterScreen() {
  const wide = useWideLayout();
  const router = useRouter();
  const [nombre, setNombre] = useState('');
  const [apellido, setApellido] = useState('');
  const [telefono, setTelefono] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [loading, setLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const { googleBusy, signInWithGoogle } = useGoogleSignIn(setErrorMsg);

  const handleRegister = async () => {
    setErrorMsg(null);
    const cleanEmail = email.trim().toLowerCase();

    if (!nombre.trim() || !apellido.trim() || !cleanEmail || !password) {
      setErrorMsg('Completa todos los campos obligatorios.');
      return;
    }
    if (password.length < 6) {
      setErrorMsg('La contraseña debe tener al menos 6 caracteres.');
      return;
    }
    if (password !== confirmPassword) {
      setErrorMsg('Las contraseñas no coinciden.');
      return;
    }

    setLoading(true);
    try {
      const { data, error } = await supabase.auth.signUp({
        email: cleanEmail,
        password,
        options: {
          data: {
            nombre: nombre.trim(),
            apellido: apellido.trim(),
            telefono: telefono.trim() || null,
            rol: 'consumidor',
          },
        },
      });

      if (error) {
        if (error.message.includes('User already registered')) {
          setErrorMsg('Este correo electrónico ya está registrado.');
        } else {
          setErrorMsg(error.message);
        }
        return;
      }

      // Si Supabase requiere confirmación de correo, session vendrá en null
      if (!data.session) {
        router.replace({
          pathname: '/auth/verify-email',
          params: { email: cleanEmail },
        });
        return;
      }

    } catch {
      setErrorMsg('No se pudo completar el registro. Intenta de nuevo.');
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
          <View style={[styles.brandHeader, responsiveStyles.centeredAuthBrand]}>
            <Image
                source={require('../../../assets/LogoR.png')}
                style={styles.logoImage}
            />
            <Text style={styles.logoText}>Benefy</Text>
          </View>

          <Text style={[styles.title, responsiveStyles.centeredText]}>Crea tu cuenta</Text>
          <Text style={[styles.subtitle, responsiveStyles.centeredText]}>
            Únete gratis y empieza a ganar beneficios en tus comercios favoritos.
          </Text>

          {errorMsg ? (
            <View style={styles.errorBox}>
              <Text style={styles.errorText}>{errorMsg}</Text>
            </View>
          ) : null}

          <View style={styles.card}>
            <View style={styles.row}>
              <View style={styles.halfInput}>
                <Text style={styles.label}>Nombre *</Text>
                <TextInput
                  placeholder="Sofía"
                  placeholderTextColor={colors.muted}
                  style={styles.input}
                  value={nombre}
                  onChangeText={setNombre}
                />
              </View>
              <View style={styles.halfInput}>
                <Text style={styles.label}>Apellido *</Text>
                <TextInput
                  placeholder="Pérez"
                  placeholderTextColor={colors.muted}
                  style={styles.input}
                  value={apellido}
                  onChangeText={setApellido}
                />
              </View>
            </View>

            <Text style={styles.label}>Teléfono (opcional)</Text>
            <TextInput
              keyboardType="phone-pad"
              placeholder="664 123 4567"
              placeholderTextColor={colors.muted}
              style={styles.input}
              value={telefono}
              onChangeText={setTelefono}
            />

            <Text style={styles.label}>Correo electrónico *</Text>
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

            <Text style={styles.label}>Contraseña *</Text>
            <TextInput
              autoCapitalize="none"
              placeholder="Mínimo 6 caracteres"
              placeholderTextColor={colors.muted}
              secureTextEntry
              style={styles.input}
              value={password}
              onChangeText={setPassword}
            />

            <Text style={styles.label}>Confirmar contraseña *</Text>
            <TextInput
              autoCapitalize="none"
              placeholder="Repite tu contraseña"
              placeholderTextColor={colors.muted}
              secureTextEntry
              style={styles.input}
              value={confirmPassword}
              onChangeText={setConfirmPassword}
            />

            <Pressable
              disabled={loading || googleBusy}
              onPress={handleRegister}
              style={({ pressed }) => [
                styles.primaryButton,
                (pressed || loading) && styles.buttonDisabled,
              ]}
            >
              {loading ? (
                <ActivityIndicator color={colors.surface} />
              ) : (
                <Text style={styles.primaryButtonText}>Crear cuenta</Text>
              )}
            </Pressable>
            <GoogleSignInButton busy={googleBusy} disabled={loading} onPress={signInWithGoogle} />
          </View>

          <View style={styles.footerRow}>
            <Text style={styles.footerText}>¿Ya tienes una cuenta? </Text>
            <Link href="/auth/login" asChild>
              <Pressable hitSlop={8}>
                <Text style={styles.footerLink}>Inicia sesión</Text>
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
  logoText: { color: colors.brandDark, fontSize: 22, fontWeight: '800', letterSpacing: -0.4 },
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
  row: { flexDirection: 'row', justifyContent: 'space-between', gap: 10 },
  halfInput: { flex: 1 },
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
    marginBottom: 14,
  },
  primaryButton: {
    backgroundColor: colors.brand,
    borderRadius: 16,
    paddingVertical: 16,
    alignItems: 'center',
    marginTop: 8,
  },
  buttonDisabled: { opacity: 0.72 },
  primaryButtonText: { color: colors.surface, fontSize: 15, fontWeight: '800' },
  footerRow: { flexDirection: 'row', justifyContent: 'center', marginTop: 24 },
  footerText: { color: colors.muted, fontSize: 14 },
  footerLink: { color: colors.brandDark, fontSize: 14, fontWeight: '800' },
});
