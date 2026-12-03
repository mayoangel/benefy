import { Image, Text, View } from 'react-native';
import { useBenefyTheme } from '../theme';

export function BusinessMark({
  nombre,
  logoUrl,
  size = 48,
}: {
  nombre: string;
  logoUrl?: string | null;
  size?: number;
}) {
  const { colors } = useBenefyTheme();
  const style = { width: size, height: size, borderRadius: 12, overflow: 'hidden' as const };
  return <View style={[style, { backgroundColor: colors.positiveSurface, alignItems: 'center', justifyContent: 'center' }]}>
    <Text style={{ color: colors.green, fontSize: size * 0.4, fontWeight: '800' }}>
      {nombre.trim().slice(0, 1).toUpperCase() || 'B'}
    </Text>
    {logoUrl && <Image source={{ uri: logoUrl }} style={{ position: 'absolute', width: size, height: size }} />}
  </View>;
}
