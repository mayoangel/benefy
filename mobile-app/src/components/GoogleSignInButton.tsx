import { Image, Pressable, StyleSheet, Text } from 'react-native';

type Props = {
  busy: boolean;
  disabled: boolean;
  onPress: () => void;
};

export function GoogleSignInButton({ busy, disabled, onPress }: Props) {
  const unavailable = disabled || busy;

  return (
    <Pressable
      accessibilityRole="button"
      accessibilityState={{ disabled: unavailable, busy }}
      disabled={unavailable}
      onPress={onPress}
      style={({ pressed }) => [
        styles.button,
        pressed && styles.pressed,
        unavailable && styles.disabled,
      ]}
    >
      <Image accessible={false} source={require('../../assets/google-g.png')} style={styles.logo} />
      <Text style={styles.label}>{busy ? 'Abriendo Google…' : 'Continuar con Google'}</Text>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  button: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    gap: 10,
    minHeight: 48,
    marginTop: 12,
    paddingVertical: 10,
    paddingHorizontal: 16,
    borderWidth: 1,
    borderColor: '#747775',
    borderRadius: 14,
    backgroundColor: '#fff',
  },
  pressed: { backgroundColor: '#f6f8fa' },
  disabled: { opacity: 0.72 },
  logo: { width: 20, height: 20, borderRadius: 10 },
  label: { color: '#1f1f1f', fontSize: 14, fontWeight: '600', flexShrink: 1 },
});
