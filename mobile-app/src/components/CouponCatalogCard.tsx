import MaterialIcons from '@expo/vector-icons/MaterialIcons';
import { Image, Pressable, StyleSheet, Text, View } from 'react-native';
import type { RecompensaCatalogo } from '../lib/api';
import { estadoRecompensa } from '../lib/loyalty';
import { createThemedStyles, useBenefyTheme } from '../theme';
import { BusinessMark } from './BusinessMark';
import { responsiveStyles } from './responsive';

export function CouponCatalogCard({ reward, balance, businessName, fuenteNombre, bannerUrl, wide, onPress }: {
  reward: RecompensaCatalogo;
  balance: number;
  businessName: string;
  fuenteNombre?: string;
  bannerUrl?: string | null;
  wide: boolean;
  onPress: () => void;
}) {
  const styles = useStyles();
  const { colors } = useBenefyTheme();
  const esVisita = reward.modalidad_alianza === 'visita';
  const esPuntosAliado = reward.modalidad_alianza === 'puntos';
  const cost = reward.costo_desbloqueo;
  const status = estadoRecompensa(reward, balance);
  const available = status === 'Disponible';
  const progress = cost > 0 ? Math.min(100, Math.max(0, balance / cost * 100)) : 100;
  const pointsLabel = esVisita
    ? 'No cuesta puntos'
    : available ? `Te quedarán ${balance - cost} pts` : status;
  const validity = reward.vigencia_dias
    ? `Vigencia de ${reward.vigencia_dias} días al obtenerlo`
    : reward.fecha_expiracion
      ? `Vigente hasta ${new Date(reward.fecha_expiracion).toLocaleDateString('es-MX')}`
      : null;
  const requisito = esVisita
    ? `Se obtiene al visitar ${fuenteNombre || 'el negocio aliado'}`
    : esPuntosAliado
      ? `${cost} puntos de ${fuenteNombre || 'tu negocio'}`
      : `${cost} pts`;
  const accion = esVisita ? 'Ver cómo obtenerlo' : available ? 'Obtener cupón' : 'Ver detalle';

  return (
    <Pressable accessibilityRole="button"
      accessibilityLabel={`${reward.titulo}, ${businessName}, ${requisito}. ${status}.`}
      accessibilityHint="Abre el detalle del cupón"
      onPress={onPress} style={({ pressed }) => [
        styles.card, wide && responsiveStyles.gridItem, pressed && styles.pressed,
      ]}>
      <View style={styles.cover}>
        <BusinessMark nombre={businessName} logoUrl={reward.negocio_logo_url} size={72} />
        {bannerUrl ? <Image source={{ uri: bannerUrl }} resizeMode="cover" style={StyleSheet.absoluteFill} /> : null}
        <View style={styles.badges}>
          <View style={[styles.badge, styles.businessBadge]}>
            <MaterialIcons name="storefront" size={14} color={colors.navy} />
            <Text numberOfLines={2} style={styles.businessName}>En {businessName}</Text>
          </View>
          <View style={[styles.badge, available ? styles.availableBadge : styles.statusBadge]}>
            {available && <MaterialIcons name="check-circle" size={14} color={colors.green} />}
            <Text style={[styles.badgeText, available && styles.availableText]}>
              {available || status === 'Vencida' || status === 'Agotada' ? status : 'En progreso'}
            </Text>
          </View>
        </View>
        <View style={styles.price}><Text style={styles.priceText}>{esVisita ? 'Sin puntos' : `${cost} pts`}</Text></View>
      </View>

      <View style={styles.body}>
        <Text accessibilityRole="header" style={styles.title}>{reward.titulo}</Text>
        {!!reward.descripcion && <Text style={styles.copy}>{reward.descripcion}</Text>}
        {reward.es_alianza && <Text style={[styles.copy, styles.alliance]}>
          {esVisita ? 'Beneficio de aliado por visita' : esPuntosAliado ? 'Beneficio de aliado con puntos' : 'Beneficio de alianza'}
        </Text>}
        <View style={styles.metadata}>
          {validity && <View style={styles.validity}>
            <MaterialIcons name="schedule" size={16} color={colors.muted} />
            <Text style={styles.copy}>{validity}</Text>
          </View>}
          <Text style={[styles.balance, available && styles.balanceAvailable]}>{pointsLabel}</Text>
        </View>
        {!esVisita && <View style={styles.progress}>
          <View style={[styles.progressFill, { width: `${progress}%` }]} />
        </View>}
        {esVisita && <Text style={styles.copy}>{requisito}</Text>}
        <View style={styles.action}>
          <MaterialIcons name={esVisita ? 'storefront' : available ? 'redeem' : 'info-outline'} size={19} color={colors.onPrimary} />
          <Text style={styles.actionText}>{accion}</Text>
        </View>
      </View>
    </Pressable>
  );
}

const useStyles = createThemedStyles(colors => StyleSheet.create({
  card: { backgroundColor: colors.panel, borderColor: colors.line, borderWidth: 1, borderRadius: 18, overflow: 'hidden' },
  pressed: { opacity: 0.72 },
  cover: { aspectRatio: 2, backgroundColor: colors.subtle, alignItems: 'center', justifyContent: 'center' },
  badges: { position: 'absolute', left: 12, right: 12, top: 12, flexDirection: 'row', alignItems: 'flex-start', justifyContent: 'space-between', gap: 8 },
  badge: { borderRadius: 20, paddingHorizontal: 9, paddingVertical: 5, flexDirection: 'row', alignItems: 'center', gap: 4 },
  businessBadge: { flexShrink: 1, backgroundColor: colors.panel },
  businessName: { flexShrink: 1, color: colors.navy, fontSize: 12, fontWeight: '700' },
  statusBadge: { backgroundColor: colors.panel },
  availableBadge: { backgroundColor: colors.positiveSurface },
  availableText: { color: colors.green },
  badgeText: { color: colors.navy, fontSize: 12, fontWeight: '700' },
  price: { position: 'absolute', bottom: 10, right: 12, backgroundColor: colors.brand, borderRadius: 10, paddingHorizontal: 12, paddingVertical: 6 },
  priceText: { color: colors.onBrand, fontWeight: '800', fontSize: 16 },
  body: { flex: 1, padding: 16, gap: 8 },
  title: { color: colors.navy, fontSize: 19, fontWeight: '800' },
  copy: { color: colors.muted, fontSize: 13, lineHeight: 19, flexShrink: 1 },
  alliance: { color: colors.green, fontWeight: '700' },
  metadata: { flexDirection: 'row', alignItems: 'center', flexWrap: 'wrap', gap: 8 },
  validity: { flexDirection: 'row', alignItems: 'center', flexShrink: 1, gap: 5 },
  balance: { color: colors.muted, backgroundColor: colors.subtle, fontSize: 12, fontWeight: '700', borderRadius: 8, paddingHorizontal: 8, paddingVertical: 4 },
  balanceAvailable: { color: colors.green, backgroundColor: colors.positiveSurface },
  progress: { height: 8, borderRadius: 4, backgroundColor: colors.line, overflow: 'hidden', marginBottom: 4 },
  progressFill: { height: '100%', borderRadius: 4, backgroundColor: colors.green },
  action: { minHeight: 48, borderRadius: 12, backgroundColor: colors.primary, flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: 8, marginTop: 'auto', padding: 8 },
  actionText: { color: colors.onPrimary, fontWeight: '800', textAlign: 'center', flexShrink: 1 },
}));
