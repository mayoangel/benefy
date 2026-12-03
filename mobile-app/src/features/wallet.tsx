import { createThemedStyles, useBenefyTheme } from '../theme';
import MaterialIcons from '@expo/vector-icons/MaterialIcons';
import { router, useLocalSearchParams, useSegments } from 'expo-router';
import { useCallback, useEffect, useMemo, useState, type ComponentProps } from 'react';
import {
  Pressable, RefreshControl, ScrollView, StyleSheet, Text, View,
} from 'react-native';

import { BusinessMark } from '../components/BusinessMark';
import { CouponBanner } from '../components/CouponBanner';
import { CouponDetailPanel } from '../components/CouponDetailPanel';
import { useWideLayout } from '../components/responsive';
import { DisplayQr } from '../components/DisplayQr';
import { DetailTicket } from '../components/DetailTicket';
import {
  useBilleteraQuery,
  useCanjearCuponMutation,
  useCatalogoQuery,
  useCuponesQuery,
  useHistorialQuery,
  useMarcarNotificacionMutation,
  useMarcarTodasNotificacionesMutation,
  useNotificacionesQuery,
} from './queries';
import { ApiError, resolverSucursalInicial, type Cupon, type Tarjeta } from '../lib/api';
import {
  cuponDisponible,
  estadoCupon,
  formatearFecha as formatDate,
  historialItems,
  nombreNegocio as businessName,
  negociosBilletera,
  type HistoryItem,
} from '../lib/loyalty';
import { Button, Card, Choice, Copy, Heading, Notice, Screen, Skeleton, useUiStyles } from './ui';

const puedeUsar = cuponDisponible;
const statusLabel = estadoCupon;

export function WalletScreen() {
  const [selectedCouponId, setSelectedCouponId] = useState<string>();
  const closeCoupon = useCallback(() => setSelectedCouponId(undefined), []);
  const { colors } = useBenefyTheme();
  const walletStyles = useWalletStyles();
  const styles = useUiStyles();
  const billetera = useBilleteraQuery();
  const cupones = useCuponesQuery();
  const [section, setSection] = useState<'Disponibles' | 'Historial'>('Disponibles');
  const [business, setBusiness] = useState('Todos');

  const businesses = useMemo(
    () => negociosBilletera(billetera.data?.saldos ?? [], billetera.data?.tarjetas ?? []),
    [billetera.data],
  );

  const allCoupons = cupones.data ?? [];
  const available = allCoupons.filter(puedeUsar);
  const past = allCoupons.filter(item => !puedeUsar(item));
  const group = section === 'Disponibles' ? available : past;
  const names = ['Todos', ...new Set([
    ...businesses.map(item => item.nombre),
    ...allCoupons.map(businessName),
  ])];
  const visible = group.filter(item => business === 'Todos' || businessName(item) === business);

  if (billetera.isLoading || cupones.isLoading) {
    return <Screen title="Mi cartera" tabs><Skeleton /></Screen>;
  }
  if (billetera.isError || cupones.isError) {
    return <Screen title="Mi cartera" tabs>
      <Notice title="No se pudo cargar tu cartera" retry={() => { void billetera.refetch(); void cupones.refetch(); }} />
    </Screen>;
  }

  return <CouponListScreen selectedCoupon={allCoupons.find(coupon => coupon.uuid === selectedCouponId)}
    onCloseCoupon={closeCoupon} title="Mi cartera" subtitle="Benefy Club" tabs headerActions={<>
    <WalletShortcut icon="history" label="Historial de movimientos" onPress={() => router.push('/(tabs)/(wallet)/history')} />
    <WalletShortcut icon="notifications-none" label="Notificaciones" onPress={() => router.push('/(tabs)/(wallet)/notifications')} />
  </>} scroll={{
    refreshControl: <RefreshControl refreshing={billetera.isFetching || cupones.isFetching}
      onRefresh={() => { void billetera.refetch(); void cupones.refetch(); }}
      tintColor={colors.green} colors={[colors.green]} progressBackgroundColor={colors.panel} />,
  }}>
    <View style={walletStyles.spread}>
      <View style={styles.flex}>
        <Text style={walletStyles.eyebrow}>Monederos activos</Text>
        <Heading>Puntos acumulados</Heading>
      </View>
      <Copy>{businesses.length} comercios</Copy>
    </View>
    {businesses.length === 0 && <Copy>Tus monederos aparecerán cuando registres una visita o recibas un beneficio.</Copy>}
    {businesses.length > 0 && <ScrollView horizontal showsHorizontalScrollIndicator={false}
      contentContainerStyle={walletStyles.carousel}>
      {businesses.map(item => <View key={item.id} style={walletStyles.wallet}>
        <View style={walletStyles.inline}>
          <BusinessMark nombre={item.nombre} logoUrl={item.logo_url} size={40} />
          <View style={styles.flex}>
            <Text style={walletStyles.walletName}>{item.nombre}</Text>
            <Text style={walletStyles.walletCaption}>Benefy Club</Text>
          </View>
        </View>
        <Text style={walletStyles.walletPoints}>{item.puntos} <Text style={walletStyles.walletCaption}>puntos</Text></Text>
        {item.tarjeta && <View style={walletStyles.progress}>
          <View style={walletStyles.track}><View style={[walletStyles.fill, {
            width: `${Math.min(item.tarjeta.sellos_actuales / item.tarjeta.meta, 1) * 100}%`,
          }]} /></View>
          <View style={walletStyles.spread}>
            <Text style={walletStyles.walletCaption}>{item.tarjeta.sellos_actuales} de {item.tarjeta.meta} sellos</Text>
            <Text style={walletStyles.walletCaption}>
              {item.tarjeta.sellos_actuales >= item.tarjeta.meta ? 'Premio listo' : `Faltan ${item.tarjeta.meta - item.tarjeta.sellos_actuales}`}
            </Text>
          </View>
        </View>}
        <Pressable accessibilityRole="button" accessibilityLabel={`Ver catálogo de ${item.nombre}`}
          onPress={() => router.push({ pathname: '/(tabs)/(wallet)/shop/[id]', params: { id: String(item.id) } })}
          style={({ pressed }) => [walletStyles.catalog, pressed && styles.dim]}>
          <MaterialIcons name="redeem" size={18} color={colors.onMint} />
          <Text style={[walletStyles.link, walletStyles.catalogText]}>Ver catálogo y canjear</Text>
        </Pressable>
      </View>)}
    </ScrollView>}

    <View style={walletStyles.banner}>
      <View style={walletStyles.bannerIcon}><MaterialIcons name="qr-code-scanner" size={24} color={colors.onMint} /></View>
      <View style={styles.flex}>
        <Heading>Canje en caja</Heading>
        <Copy>Abre el QR de un cupón disponible y muéstralo al personal del comercio.</Copy>
      </View>
    </View>

    <View style={walletStyles.segment}>
      {(['Disponibles', 'Historial'] as const).map(label => {
        const selected = section === label;
        const count = label === 'Disponibles' ? available.length : past.length;
        return <Pressable key={label} accessibilityRole="tab" accessibilityState={{ selected }}
          onPress={() => setSection(label)} style={({ pressed }) => [walletStyles.segmentItem, selected && walletStyles.segmentSelected, pressed && styles.dim]}>
          <MaterialIcons name={label === 'Disponibles' ? 'confirmation-number' : 'history'} size={18} color={selected ? colors.green : colors.muted} />
          <Text style={[walletStyles.segmentLabel, selected && walletStyles.link]}>{label} ({count})</Text>
        </Pressable>;
      })}
    </View>
    {group.length > 0 && <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={walletStyles.filters}>
      {names.map(name => <Pressable key={name} accessibilityRole="button" accessibilityState={{ selected: business === name }}
        onPress={() => setBusiness(name)} style={({ pressed }) => [walletStyles.chip, business === name && walletStyles.chipSelected, pressed && styles.dim]}>
        <Text style={[walletStyles.link, business === name && walletStyles.chipText]}>{name}</Text>
      </Pressable>)}
    </ScrollView>}
    {visible.length === 0 && <Notice title={section === 'Disponibles' ? 'No hay cupones disponibles' : 'No hay cupones en el historial'}
      message={business !== 'Todos' && group.length > 0 ? 'Selecciona otro comercio para ver más cupones.' : undefined} />}
    {visible.map(coupon => <WalletTicket key={coupon.uuid} coupon={coupon} onDetail={() => setSelectedCouponId(coupon.uuid)} />)}
  </CouponListScreen>;
}

function WalletShortcut({ icon, label, onPress }: { icon: 'history' | 'notifications-none'; label: string; onPress: () => void }) {
  const { colors } = useBenefyTheme();
  const walletStyles = useWalletStyles();
  const styles = useUiStyles();
  return <Pressable accessibilityRole="button" accessibilityLabel={label} onPress={onPress}
    style={({ pressed }) => [walletStyles.shortcut, pressed && styles.dim]}>
    <MaterialIcons name={icon} size={22} color={colors.navy} />
  </Pressable>;
}

export function CouponsScreen() {
  const { coupon: openedCouponId } = useLocalSearchParams<{ coupon?: string }>();
  const [selectedCouponId, setSelectedCouponId] = useState<string>();
  const closeCoupon = useCallback(() => {
    setSelectedCouponId(undefined);
    if (openedCouponId) router.setParams({ coupon: undefined });
  }, [openedCouponId]);
  const cupones = useCuponesQuery();
  if (cupones.isLoading) return <Screen title="Mis cupones"><Skeleton /></Screen>;
  if (cupones.isError) return <Screen title="Mis cupones">
    <Notice title="No se pudieron cargar tus cupones" retry={() => void cupones.refetch()} />
  </Screen>;
  const items = cupones.data ?? [];
  const disponibles = items.filter(puedeUsar);
  const historial = items.filter(item => !puedeUsar(item));
  return <CouponListScreen selectedCoupon={items.find(coupon => coupon.uuid === (selectedCouponId ?? openedCouponId))}
    onCloseCoupon={closeCoupon} title="Mis cupones" subtitle="Disponibles e historial">
    {items.length === 0 && <Notice title="Aún no tienes cupones" message="Adquiere una recompensa desde el catálogo de un negocio." />}
    {disponibles.length > 0 && <Heading>Disponibles</Heading>}
    {disponibles.map(coupon => <WalletTicket key={coupon.uuid} coupon={coupon} onDetail={() => setSelectedCouponId(coupon.uuid)} />)}
    {historial.length > 0 && <Heading>Historial</Heading>}
    {historial.map(coupon => <WalletTicket key={coupon.uuid} coupon={coupon} onDetail={() => setSelectedCouponId(coupon.uuid)} />)}
    <Button label="Ir a mi cartera" kind="quiet" onPress={() => router.navigate('/wallet')} />
  </CouponListScreen>;
}

export function BusinessCouponsScreen() {
  const [selectedCouponId, setSelectedCouponId] = useState<string>();
  const closeCoupon = useCallback(() => setSelectedCouponId(undefined), []);
  const params = useLocalSearchParams<{ id?: string }>();
  const negocioId = Number(params.id);
  const cupones = useCuponesQuery();
  if (cupones.isLoading) return <Screen title="Cupones del negocio"><Skeleton /></Screen>;
  if (cupones.isError) return <Screen title="Cupones del negocio">
    <Notice title="No se pudieron cargar los cupones" retry={() => void cupones.refetch()} />
  </Screen>;
  const items = (cupones.data ?? []).filter(item => item.negocio === negocioId);
  const nombre = items[0]?.negocio_nombre;
  return <CouponListScreen selectedCoupon={items.find(coupon => coupon.uuid === selectedCouponId)}
    onCloseCoupon={closeCoupon} title="Tus cupones" subtitle={nombre ?? undefined}>
    {items.length === 0 && <Notice title="Aún no tienes cupones de este negocio" />}
    {items.map(coupon => <WalletTicket key={coupon.uuid} coupon={coupon} onDetail={() => setSelectedCouponId(coupon.uuid)} />)}
  </CouponListScreen>;
}

function CouponListScreen({ selectedCoupon, onCloseCoupon, ...screen }: ComponentProps<typeof Screen> & {
  selectedCoupon?: Cupon;
  onCloseCoupon: () => void;
}) {
  const styles = useUiStyles();
  const wide = useWideLayout();
  return <View style={styles.flex}>
    <View style={styles.flex} accessibilityElementsHidden={!!selectedCoupon}
      importantForAccessibility={selectedCoupon ? 'no-hide-descendants' : 'auto'}>
      <Screen {...screen} />
    </View>
    {selectedCoupon && <CouponDetailPanel wide={wide} onClose={onCloseCoupon}
      footer={<CouponRedeemAction coupon={selectedCoupon} onPrepare={onCloseCoupon} />}>
      <CouponDetails coupon={selectedCoupon} />
    </CouponDetailPanel>}
  </View>;
}

function useCouponPaths() {
  const segments = useSegments();
  return segments.includes('(home)') ? {
    list: '/(tabs)/(home)/coupons',
    redeem: '/(tabs)/(home)/redeem/[id]',
  } as const : {
    list: '/(tabs)/(wallet)/coupons',
    redeem: '/(tabs)/(wallet)/redeem/[id]',
  } as const;
}

function WalletTicket({ coupon, onDetail }: { coupon: Cupon; onDetail: () => void }) {
  const styles = useUiStyles();
  const walletStyles = useWalletStyles();
  const status = statusLabel(coupon);
  const available = status === 'Disponible';
  const paths = useCouponPaths();
  const origen = coupon.es_alianza_visita
    ? `Por tu visita en ${coupon.negocio_aliado_origen?.nombre || 'un negocio aliado'}`
    : coupon.negocio_puntos_origen
      ? `Con puntos de ${coupon.negocio_puntos_origen.nombre}`
      : null;
  return <View style={walletStyles.ticket}>
    <Pressable accessibilityRole="button" accessibilityLabel={`Ver detalle de ${coupon.titulo_beneficio}`} onPress={onDetail}
      style={({ pressed }) => [walletStyles.ticketHead, pressed && styles.dim]}>
      <BusinessMark nombre={businessName(coupon)} logoUrl={coupon.negocio_logo_url} size={54} />
      <View style={styles.flex}>
        <View style={walletStyles.spread}>
          <Text style={walletStyles.link}>{businessName(coupon)}</Text>
          <Text style={[walletStyles.badge, available && walletStyles.badgeActive]}>{status}</Text>
        </View>
        {coupon.es_alianza ? <Text style={walletStyles.link}>Cupón de alianza</Text> : null}
        <Heading>{coupon.titulo_beneficio}</Heading>
        <Copy>{coupon.descripcion_beneficio}</Copy>
        {origen ? <Copy>{origen}</Copy> : null}
        <Copy>{status === 'Vencido' ? 'Venció el' : 'Vigente hasta'} {formatDate(coupon.fecha_expiracion)}</Copy>
      </View>
    </Pressable>
    <View style={walletStyles.perforation}>
      <View style={walletStyles.dash} />
      <View style={[walletStyles.notch, walletStyles.notchStart]} />
      <View style={[walletStyles.notch, walletStyles.notchEnd]} />
    </View>
    <View style={walletStyles.ticketFoot}>
      <View style={styles.flex}>
        <Copy>{available ? 'Código de canje disponible' : 'Consulta el detalle del cupón'}</Copy>
      </View>
      <Button icon={available ? 'qr-code' : 'chevron-right'} label={available ? 'Mostrar QR' : 'Ver detalle'}
        kind={available ? 'primary' : 'quiet'}
        onPress={available ? () => router.push({ pathname: paths.redeem, params: { id: coupon.uuid } }) : onDetail} />
    </View>
  </View>;
}

export function CouponScreen() {
  const { id } = useLocalSearchParams<{ id?: string }>();
  const cupones = useCuponesQuery();
  const coupon = cupones.data?.find(item => item.uuid === id);
  if (cupones.isLoading) return <Screen title="Detalle del cupón"><Skeleton /></Screen>;
  if (cupones.isError || !coupon) return <Screen title="Detalle del cupón">
    <Notice title="Este cupón ya no está disponible" retry={() => void cupones.refetch()} />
  </Screen>;
  return <Screen title="Detalle del cupón" footer={<CouponRedeemAction coupon={coupon} />}>
    <CouponDetails coupon={coupon} />
  </Screen>;
}

function CouponRedeemAction({ coupon, onPrepare }: { coupon: Cupon; onPrepare?: () => void }) {
  const { colors } = useBenefyTheme();
  const paths = useCouponPaths();
  if (!puedeUsar(coupon)) return null;
  return <View style={{ paddingHorizontal: 16, paddingVertical: 10,
    backgroundColor: colors.panel, borderTopWidth: 1, borderTopColor: colors.line }}>
    <Button icon="qr-code" label="Preparar canje" onPress={() => {
      onPrepare?.();
      router.push({ pathname: paths.redeem, params: { id: coupon.uuid } });
    }} />
  </View>;
}

function CouponDetails({ coupon }: { coupon: Cupon }) {
  const walletStyles = useWalletStyles();
  const status = statusLabel(coupon);
  const disponible = status === 'Disponible';
  return <View style={walletStyles.couponDetail}>
    <CouponBanner url={coupon.negocio_banner_url} />
    <View style={walletStyles.couponDetailHero}>
      <Text accessibilityRole="header" style={walletStyles.couponDetailTitle}>{coupon.titulo_beneficio}</Text>
      <Text style={[walletStyles.couponDetailStatus, (disponible || coupon.status === 'canjeado') && walletStyles.couponDetailPositive]}>
        {status}
      </Text>
      {disponible && <Copy>Vigente hasta {formatDate(coupon.fecha_expiracion)}</Copy>}
    </View>
    {coupon.es_alianza ? <Copy>
      Se canjea en {businessName(coupon)}.
      {coupon.es_alianza_visita
        ? ` Lo obtuviste por tu visita en ${coupon.negocio_aliado_origen?.nombre || 'un negocio aliado'}.`
        : coupon.negocio_puntos_origen
          ? ` Los puntos se descontaron de ${coupon.negocio_puntos_origen.nombre}.`
          : ''}
    </Copy> : null}
    {!!coupon.descripcion_beneficio && <Copy>{coupon.descripcion_beneficio}</Copy>}
    {(!!coupon.condiciones_beneficio || disponible) && <View style={walletStyles.couponDetailConditions}>
      <Heading>Condiciones</Heading>
      {!!coupon.condiciones_beneficio && <Copy>{coupon.condiciones_beneficio}</Copy>}
      {disponible && <Copy>Presenta el código en el comercio. El canje es de un solo uso y se valida en el servidor.</Copy>}
    </View>}
  </View>;
}

function formatQrTime(seconds: number) {
  const minutes = String(Math.floor(seconds / 60)).padStart(2, '0');
  return `${minutes}:${String(seconds % 60).padStart(2, '0')}`;
}

export function RedeemScreen() {
  const { colors } = useBenefyTheme();
  const wide = useWideLayout();
  const styles = useUiStyles();
  const walletStyles = useWalletStyles();
  const { id } = useLocalSearchParams<{ id?: string }>();
  const paths = useCouponPaths();
  const cupones = useCuponesQuery();
  const canjear = useCanjearCuponMutation();
  const coupon = cupones.data?.find(item => item.uuid === id);
  const catalogo = useCatalogoQuery(coupon?.negocio ?? undefined);
  const [sucursalId, setSucursalId] = useState<number>();
  const [resultado, setResultado] = useState<Awaited<ReturnType<typeof canjear.mutateAsync>>>();
  const [error, setError] = useState('');
  const [now, setNow] = useState(() => Date.now());
  const [desfaseServidor, setDesfaseServidor] = useState(0);
  const [showUsedPanel, setShowUsedPanel] = useState(false);
  const closeUsedPanel = useCallback(() => setShowUsedPanel(false), []);
  const status = coupon ? statusLabel(coupon) : undefined;

  useEffect(() => {
    if (!resultado) return;
    const deadline = Date.parse(resultado.canje.expira_en);
    const timer = setInterval(() => {
      const current = Date.now() + desfaseServidor;
      setNow(current);
      if (current >= deadline) clearInterval(timer);
    }, 500);
    return () => clearInterval(timer);
  }, [resultado, desfaseServidor]);

  if (cupones.isLoading) return <Screen title="Canjear cupón"><Skeleton /></Screen>;
  if (cupones.isError || !coupon) return <Screen title="Canjear cupón">
    <Notice title="Este cupón ya no está disponible" retry={() => void cupones.refetch()} />
  </Screen>;

  const snapshotSeleccionado = coupon.canje_snapshot?.ambito === 'seleccionadas';
  const autorizadas = coupon.canje_snapshot?.sucursales ?? [];
  const requiereCatalogo = !snapshotSeleccionado;
  const sucursales = snapshotSeleccionado
    ? autorizadas.map(s => ({ id: s.id, nombre: s.nombre, direccion: '', ciudad: '' }))
    : catalogo.data?.sucursales ?? [];
  const sinSucursalesAutorizadas = snapshotSeleccionado && sucursales.length === 0;
  const seleccionValida = sucursalId !== undefined && sucursales.some(s => s.id === sucursalId) ? sucursalId : undefined;
  const sucursalEfectiva = seleccionValida ?? resolverSucursalInicial(sucursales);
  const sucursalNombre = sucursales.find(s => s.id === sucursalEfectiva)?.nombre;
  const faltaSeleccion = sucursales.length > 1 && sucursalEfectiva === undefined;

  const generar = () => {
    setError('');
    canjear.mutate({ uuid: coupon.uuid, sucursal: sucursalEfectiva }, {
      onSuccess: data => {
        const servidor = Date.parse(data.canje.servidor_ahora);
        const desfase = Number.isFinite(servidor) ? servidor - Date.now() : 0;
        setDesfaseServidor(desfase);
        setNow(Number.isFinite(servidor) ? servidor : Date.now());
        setResultado(data);
      },
      onError: err => {
        if (err instanceof ApiError && (
          err.codigo === 'sucursal_invalida'
          || err.codigo === 'sucursal_no_encontrada'
          || err.codigo === 'sucursal_inactiva'
          || err.codigo === 'sucursal_no_autorizada'
          || err.codigo === 'sucursal_requerida'
          || err.codigo === 'sucursales_no_disponibles'
        )) {
          const mensajes: Record<string, string> = {
            sucursal_inactiva: 'La sucursal seleccionada está inactiva. Elige otra sucursal.',
            sucursal_no_autorizada: 'Esa sucursal no está autorizada para este beneficio. Elige una de las permitidas.',
            sucursal_requerida: 'Elige la sucursal donde presentarás el cupón.',
            sucursales_no_disponibles: 'Este beneficio ya no tiene sucursales autorizadas disponibles. Contacta al comercio.',
          };
          setError(mensajes[err.codigo] || 'La sucursal seleccionada ya no está disponible. Actualizamos la lista; elige de nuevo.');
          setSucursalId(undefined);
          if (requiereCatalogo) void catalogo.refetch();
          return;
        }
        setError(err instanceof Error ? err.message : 'No se pudo iniciar el canje.');
      },
    });
  };

  if (resultado) {
    const duration = Math.max(0, resultado.canje.duracion_segundos);
    const remaining = Math.ceil((Date.parse(resultado.canje.expira_en) - now) / 1000);
    const seconds = Number.isFinite(remaining) ? Math.max(0, Math.min(duration, remaining)) : 0;
    const elapsed = duration - seconds;
    const progress = duration > 0 ? elapsed / duration * 100 : 100;
    const elapsedLabel = `${formatQrTime(elapsed)} de ${formatQrTime(duration)}`;
    return <View style={styles.flex}>
      <View style={styles.flex} accessibilityElementsHidden={showUsedPanel}
        importantForAccessibility={showUsedPanel ? 'no-hide-descendants' : 'auto'}>
        <Screen title="Código de canje" subtitle={businessName(coupon)}>
          {seconds > 0 && <View style={walletStyles.banner}>
            <View style={walletStyles.bannerIcon}><MaterialIcons name="info-outline" size={24} color={colors.onMint} /></View>
            <View style={styles.flex}><Heading>Muestra este QR al comercio</Heading>
              <Copy>El cupón ya fue reservado en el servidor. El personal verifica el código.</Copy></View>
          </View>}
          <View style={{ alignItems: 'center', gap: 12 }}>
            {seconds > 0 && <DisplayQr value={resultado.canje.token_validacion} label="Código QR de canje" maxSize={240} />}
            <Text style={{ color: seconds ? colors.green : colors.dangerText, fontSize: 20, fontWeight: '800' }}>
              {seconds ? `${formatQrTime(seconds)} restantes` : 'Código vencido'}
            </Text>
            <Copy>{businessName(coupon)}</Copy>
            {sucursalNombre ? <Copy>Sucursal: {sucursalNombre}</Copy> : null}
          </View>
          <View style={walletStyles.qrProgress} accessible accessibilityRole="progressbar"
            accessibilityLabel="Tiempo transcurrido" accessibilityValue={{ min: 0, max: 100, now: Math.round(progress), text: elapsedLabel }}>
            <View style={walletStyles.spread}><Copy>Tiempo transcurrido</Copy><Copy>{elapsedLabel}</Copy></View>
            <View style={walletStyles.qrTrack}>
              <View style={[walletStyles.qrFill, { width: `${progress}%` }]} />
            </View>
          </View>
          <CouponBanner url={coupon.negocio_banner_url} />
          <Button label="Marcar como canjeado" icon="check" kind="quiet" onPress={() => setShowUsedPanel(true)} />
          {seconds === 0 && <Button label="Volver a mi cartera" onPress={() => router.navigate('/wallet')} />}
        </Screen>
      </View>
      {showUsedPanel && <CouponDetailPanel wide={wide} onClose={closeUsedPanel}
        title="¿Ya usaste el cupón?">
        <View style={walletStyles.couponPanelContent}>
          <Copy>Confirma cuando el comercio haya aceptado el código. Volverás a Mis cupones.</Copy>
          <Button label="Confirmar canje" onPress={() => {
            closeUsedPanel();
            router.dismissTo(paths.list);
          }} />
        </View>
      </CouponDetailPanel>}
    </View>;
  }

  return <Screen title="Canjear cupón" subtitle={businessName(coupon)}>
    <CouponBanner url={coupon.negocio_banner_url} />
    <DetailTicket title={coupon.titulo_beneficio} subtitle={status || 'Cupón'} status={status || 'No disponible'}
      available={status === 'Disponible'}>
      <Copy>{coupon.descripcion_beneficio}</Copy>
      <Copy>Vigente hasta {formatDate(coupon.fecha_expiracion)}</Copy>
    </DetailTicket>
    {status === 'Disponible' ? <Card>
      <Heading>Validación en caja</Heading>
      <Copy>Al generar el código, el cupón se consumirá y no podrá reutilizarse. Es irreversible. Muéstralo solo cuando vayas a canjearlo.</Copy>
      {coupon.negocio != null && <>
        {sinSucursalesAutorizadas && <Text accessibilityRole="alert" style={{ color: colors.dangerText }}>
          Este beneficio ya no tiene sucursales autorizadas disponibles. Contacta al comercio.
        </Text>}
        {requiereCatalogo && catalogo.isLoading && <Copy>Cargando sucursales…</Copy>}
        {requiereCatalogo && catalogo.isError && <>
          <Text accessibilityRole="alert" style={{ color: colors.dangerText }}>No se pudieron cargar las sucursales</Text>
          <Button label="Reintentar" kind="quiet" onPress={() => { void catalogo.refetch(); }} />
        </>}
        {!sinSucursalesAutorizadas && (!requiereCatalogo || (!catalogo.isLoading && !catalogo.isError))
          && sucursales.length > 1 && <>
          <Heading>Sucursal para el canje</Heading>
          <Copy>Elige dónde presentarás el código.</Copy>
          <View style={styles.row}>
            {sucursales.map(s => {
              const selected = sucursalEfectiva === s.id;
              return <Pressable key={s.id} accessibilityRole="button" accessibilityLabel={s.nombre}
                accessibilityState={{ selected }} onPress={() => setSucursalId(s.id)}
                style={({ pressed }) => [walletStyles.chip, selected && walletStyles.chipSelected, pressed && styles.dim]}>
                <Text style={[walletStyles.link, selected && walletStyles.chipText]}>{s.nombre}</Text>
              </Pressable>;
            })}
          </View>
        </>}
        {!sinSucursalesAutorizadas && (!requiereCatalogo || (!catalogo.isLoading && !catalogo.isError))
          && sucursales.length === 1 && <Copy>Canjearás en {sucursales[0].nombre}.</Copy>}
        {!sinSucursalesAutorizadas && requiereCatalogo && !catalogo.isLoading && !catalogo.isError
          && sucursales.length === 0
          && <Copy>Este negocio no tiene sucursales activas. El canje se registrará sin sucursal.</Copy>}
      </>}
      {error !== '' && <Text accessibilityRole="alert" style={{ color: colors.dangerText }}>{error}</Text>}
      <Button label={canjear.isPending ? 'Generando…' : 'Generar código de canje'} icon="qr-code"
        disabled={canjear.isPending || sinSucursalesAutorizadas
          || (requiereCatalogo && (catalogo.isLoading || catalogo.isError))
          || faltaSeleccion} onPress={generar} />
    </Card> : <Notice title={status === 'Canjeado' ? 'Este cupón ya fue utilizado' : 'Este cupón no está disponible'} />}
    <Button label="Ver en mi cartera" kind="quiet" onPress={() => router.navigate('/wallet')} />
  </Screen>;
}

export function HistoryScreen() {
  const { colors } = useBenefyTheme();
  const wide = useWideLayout();
  const styles = useUiStyles();
  const historyStyles = useHistoryStyles();
  const history = useHistorialQuery();
  const [business, setBusiness] = useState('Todos');
  const [period, setPeriod] = useState<'Todo el periodo' | 'Hoy' | 'Últimos 7 días' | 'Últimos 30 días'>('Todo el periodo');
  const [selected, setSelected] = useState<HistoryItem>();
  const closeDetail = useCallback(() => setSelected(undefined), []);
  const [now, setNow] = useState(Date.now);
  const allItems = history.data ? historialItems(history.data) : [];
  const names = ['Todos', ...new Set(allItems.map(item => item.business))];
  const since = period === 'Hoy'
    ? new Date(now).setHours(0, 0, 0, 0)
    : period === 'Últimos 7 días' ? now - 7 * 86400000
      : period === 'Últimos 30 días' ? now - 30 * 86400000 : 0;
  const items = allItems.filter(item => Date.parse(item.date) >= since && (business === 'Todos' || item.business === business));
  const dates = new Map<string, HistoryItem[]>();
  for (const item of items) {
    const date = formatDate(item.date);
    const group = dates.get(date);
    if (group) group.push(item);
    else dates.set(date, [item]);
  }

  if (history.isLoading) return <Screen title="Historial de movimientos"><Skeleton /></Screen>;
  if (history.isError) return <Screen title="Historial de movimientos">
    <Notice title="No se pudo cargar el historial" retry={() => void history.refetch()} />
  </Screen>;

  return <View style={styles.flex}>
    <View style={styles.flex} accessibilityElementsHidden={!!selected}
      importantForAccessibility={selected ? 'no-hide-descendants' : 'auto'}>
      <Screen title="Historial de movimientos" scroll={{
        refreshControl: <RefreshControl refreshing={history.isFetching} tintColor={colors.green}
          colors={[colors.green]} onRefresh={() => { setNow(Date.now()); void history.refetch(); }} />,
    }}>
        <Card>
          <Heading>Filtros</Heading>
          <Copy>Periodo</Copy><Choice values={['Todo el periodo', 'Hoy', 'Últimos 7 días', 'Últimos 30 días']} value={period} onChange={setPeriod} />
          <Copy>Negocio</Copy><Choice values={names} value={business} onChange={setBusiness} />
        </Card>
        {items.length === 0 && <Notice title={allItems.length ? 'No hay movimientos para estos filtros' : 'Aún no tienes movimientos'}
          message={allItems.length ? 'Prueba otro periodo o comercio.' : 'Tus visitas, puntos y canjes aparecerán aquí.'} />}
        {[...dates].map(([date, group]) => <View key={date} style={historyStyles.group}>
          <Text accessibilityRole="header" style={historyStyles.date}>{date}</Text>
          <View style={historyStyles.list}>
            {group.map((item, index) => <Pressable key={item.id} accessibilityRole="button"
              accessibilityLabel={`${item.kind}, ${item.business}, ${item.detail}`}
              onPress={() => setSelected(item)}
              style={({ pressed }) => [historyStyles.item, index > 0 && historyStyles.separator, pressed && styles.dim]}>
              <View style={historyStyles.icon}>
                <MaterialIcons name={item.icon} size={21} color={item.icon === 'stars' ? colors.green : colors.navy} />
              </View>
              <View style={styles.flex}>
                <Text style={historyStyles.title}>{item.kind}</Text>
                <Copy>{item.business}</Copy>
              </View>
              {item.points != null && <Text style={[historyStyles.amount, item.points > 0 && historyStyles.gain]}>
                {item.points > 0 ? '+' : ''}{item.points} pts
              </Text>}
              <MaterialIcons name="chevron-right" size={20} color={colors.muted} />
            </Pressable>)}
          </View>
        </View>)}
      </Screen>
    </View>
    {selected && <CouponDetailPanel wide={wide} onClose={closeDetail} title={selected.kind}>
      <Card>
        <Heading>{selected.business}</Heading>
        <Copy>{formatDate(selected.date)}</Copy>
        <Copy>{selected.detail}</Copy>
      </Card>
    </CouponDetailPanel>}
  </View>;
}

const useHistoryStyles = createThemedStyles(colors => StyleSheet.create({
  group: { gap: 8 },
  date: { color: colors.muted, fontSize: 13, fontWeight: '700' },
  list: { borderRadius: 16, borderWidth: 1, borderColor: colors.line, backgroundColor: colors.panel, overflow: 'hidden' },
  item: { minHeight: 64, paddingHorizontal: 12, paddingVertical: 10, flexDirection: 'row', alignItems: 'center', gap: 8 },
  separator: { borderTopWidth: 1, borderTopColor: colors.line },
  icon: { width: 40, height: 40, borderRadius: 12, alignItems: 'center', justifyContent: 'center', backgroundColor: colors.subtle },
  title: { color: colors.navy, fontSize: 14, fontWeight: '800' },
  amount: { color: colors.navy, backgroundColor: colors.subtle, paddingHorizontal: 8, paddingVertical: 4,
    borderRadius: 8, fontSize: 12, fontWeight: '800', fontVariant: ['tabular-nums'] },
  gain: { color: colors.green, backgroundColor: colors.positiveSurface },
}));

export function DynamicsScreen() {
  const wallet = useBilleteraQuery();
  const styles = useUiStyles();
  const { colors } = useBenefyTheme();
  if (wallet.isLoading) return <Screen title="Mis tarjetas"><Skeleton /></Screen>;
  if (wallet.isError) return <Screen title="Mis tarjetas">
    <Notice title="No se pudieron cargar tus tarjetas" retry={() => void wallet.refetch()} />
  </Screen>;
  const cards = wallet.data?.tarjetas ?? [];
  return <Screen title="Mis tarjetas" subtitle="Progreso real de sellos" scroll={{
    refreshControl: <RefreshControl refreshing={wallet.isRefetching}
      onRefresh={() => void wallet.refetch()} tintColor={colors.green} colors={[colors.green]} />,
  }}>
    {cards.length === 0 && <Notice title="No tienes tarjetas activas" message="Registra una visita en un comercio con tarjeta de sellos." />}
    {cards.map(card => <Card key={card.id}>
      <View style={styles.row}>
        <BusinessMark nombre={card.negocio_nombre || 'Comercio'} logoUrl={card.negocio_logo_url} size={40} />
        <View style={styles.flex}><Heading>{card.negocio_nombre || 'Comercio'}</Heading>
          <Copy>{card.recompensa_titulo || 'Recompensa de la tarjeta'}</Copy></View>
      </View>
      <StampProgress card={card} />
    </Card>)}
  </Screen>;
}

function StampProgress({ card }: { card: Tarjeta }) {
  const styles = useStampStyles();
  const { colors } = useBenefyTheme();
  const percentage = card.meta > 0
    ? Math.floor(Math.min(1, Math.max(0, card.sellos_actuales / card.meta)) * 100)
    : 0;
  const summary = `${card.sellos_actuales} de ${card.meta} sellos (${percentage}%)`;
  const status = card.estado === 'completado' ? 'Completada'
    : card.estado === 'anulado' ? 'Anulada' : 'En curso';
  // Keep the panel compact even for unusually large goals.
  const abbreviated = card.meta > 20;
  const positions = Array.from({ length: abbreviated ? 19 : card.meta }, (_, index) => index + 1);
  if (abbreviated) positions.push(card.meta);

  return <View style={styles.panel}>
    <View accessible accessibilityRole="progressbar" accessibilityLabel="Progreso actual"
      accessibilityValue={{ min: 0, max: 100, now: percentage, text: summary }}>
      <View style={styles.header}>
        <Text style={styles.label}>Progreso actual</Text>
        <Text style={styles.summary}>{summary}</Text>
      </View>
      <View style={styles.track}>
        <View style={[styles.fill, { width: `${percentage}%` }]} />
      </View>
    </View>
    <View style={styles.grid} accessibilityElementsHidden importantForAccessibility="no-hide-descendants">
      {positions.map(position => {
        const earned = position <= card.sellos_actuales;
        const goal = position === card.meta;
        const icon = goal ? 'redeem' : earned ? 'check' : 'hourglass-empty';
        return <View key={position} style={styles.stamp}>
          <View style={[styles.circle, goal && styles.goal, earned && styles.earned]}>
            <MaterialIcons name={icon} size={21}
              color={earned ? colors.onMint : goal ? colors.green : colors.muted} />
          </View>
          <Text style={[styles.number, goal && styles.summary]}>#{position}</Text>
        </View>;
      })}
    </View>
    {abbreviated && <Copy>Se muestran los primeros 19 sellos y el sello de la meta.</Copy>}
    <Copy>{status}</Copy>
  </View>;
}

const useStampStyles = createThemedStyles(colors => StyleSheet.create({
  panel: { backgroundColor: colors.subtle, borderRadius: 14, padding: 12, gap: 12 },
  header: { flexDirection: 'row', justifyContent: 'space-between', flexWrap: 'wrap', gap: 4, marginBottom: 8 },
  label: { color: colors.navy, fontSize: 13, fontWeight: '700' },
  summary: { color: colors.green, fontSize: 13, fontWeight: '800' },
  track: { height: 8, backgroundColor: colors.line, borderRadius: 4, overflow: 'hidden' },
  fill: { height: '100%', backgroundColor: colors.green, borderRadius: 4 },
  grid: { flexDirection: 'row', flexWrap: 'wrap', rowGap: 10 },
  stamp: { width: '20%', minWidth: 44, alignItems: 'center', gap: 4 },
  circle: { width: 42, height: 42, borderRadius: 21, backgroundColor: colors.line,
    alignItems: 'center', justifyContent: 'center' },
  goal: { backgroundColor: colors.positiveSurface },
  earned: { backgroundColor: colors.mint },
  number: { color: colors.navy, fontSize: 12, fontWeight: '700' },
}));

export function NotificationsScreen() {
  const styles = useUiStyles();
  const walletStyles = useWalletStyles();
  const { colors } = useBenefyTheme();
  const notificaciones = useNotificacionesQuery();
  const marcar = useMarcarNotificacionMutation();
  const marcarTodas = useMarcarTodasNotificacionesMutation();
  const [filter, setFilter] = useState<'Todas' | 'No leídas'>('Todas');
  const items = notificaciones.data ?? [];
  const unread = items.filter(item => !item.leida);
  const group = filter === 'Todas' ? items : unread;

  if (notificaciones.isLoading) return <Screen title="Notificaciones"><Skeleton /></Screen>;
  if (notificaciones.isError) return <Screen title="Notificaciones">
    <Notice title="No se pudieron cargar las notificaciones" retry={() => void notificaciones.refetch()} />
  </Screen>;

  return <Screen title="Notificaciones" subtitle="Avisos de Benefy" scroll={{
    refreshControl: <RefreshControl refreshing={notificaciones.isFetching}
      onRefresh={() => void notificaciones.refetch()} tintColor={colors.green} colors={[colors.green]} />,
  }}>
    <View style={walletStyles.spread}>
      <Copy>{unread.length ? `${unread.length} sin leer` : 'Todo al día'}</Copy>
      <Button label="Marcar todo como leído" kind="quiet" disabled={!unread.length || marcarTodas.isPending}
        onPress={() => marcarTodas.mutate(unread.map(item => item.id))} />
    </View>
    <Choice values={['Todas', 'No leídas'] as const} value={filter} onChange={setFilter} />
    {group.length === 0 && <Notice title={filter === 'No leídas' ? 'No tienes avisos sin leer' : 'No tienes notificaciones'} />}
    {group.map(item => <Card key={item.id}>
      <View style={styles.row}>
        <View style={{ width: 38, height: 38, borderRadius: 19, backgroundColor: item.leida ? colors.subtle : colors.mint,
          alignItems: 'center', justifyContent: 'center' }}>
          <MaterialIcons name={item.tipo === 'cupon' ? 'redeem' : 'notifications-none'} size={20}
            color={item.leida ? colors.muted : colors.onMint} />
        </View>
        <View style={styles.flex}>
          <Text style={{ color: colors.green, fontSize: 11, fontWeight: '800', textTransform: 'uppercase' }}>{item.tipo}</Text>
          <Heading>{item.titulo}</Heading>
          <Copy>{item.cuerpo}</Copy>
          <Copy>{formatDate(item.fecha_envio)}</Copy>
        </View>
        {!item.leida && <Button label="Leída" kind="quiet" disabled={marcar.isPending}
          onPress={() => marcar.mutate(item.id)} />}
      </View>
    </Card>)}
  </Screen>;
}

const useWalletStyles = createThemedStyles(colors => StyleSheet.create({
  couponPanelContent: { gap: 14 },
  couponDetail: { gap: 24 },
  couponDetailHero: { alignItems: 'center', gap: 6, paddingHorizontal: 12 },
  couponDetailTitle: { color: colors.navy, fontSize: 28, fontWeight: '800', textAlign: 'center' },
  couponDetailStatus: { color: colors.muted, fontSize: 14, fontWeight: '700' },
  couponDetailPositive: { color: colors.green },
  couponDetailConditions: { gap: 6, paddingHorizontal: 2 },
  qrProgress: { gap: 6 },
  qrTrack: { height: 8, backgroundColor: colors.line, borderRadius: 4, overflow: 'hidden' },
  qrFill: { height: '100%', backgroundColor: colors.green, borderRadius: 4 },
  inline: { flexDirection: 'row', alignItems: 'center', gap: 10 },
  spread: { flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between', gap: 6 },
  shortcut: { width: 44, height: 44, alignItems: 'center', justifyContent: 'center' },
  eyebrow: { color: colors.green, fontWeight: '800', fontSize: 11, textTransform: 'uppercase', letterSpacing: 0.6, marginBottom: 4 },
  carousel: { gap: 12 },
  wallet: { width: 272, borderRadius: 22, backgroundColor: colors.brand, padding: 18, gap: 12 },
  walletName: { color: colors.onBrand, fontWeight: '800', fontSize: 16 },
  walletCaption: { color: colors.mint, fontWeight: '600', fontSize: 12 },
  walletPoints: { color: colors.onBrand, fontWeight: '800', fontSize: 34, fontVariant: ['tabular-nums'] },
  progress: { gap: 5 },
  track: { backgroundColor: 'rgba(255,255,255,0.18)', height: 6, borderRadius: 3, overflow: 'hidden' },
  fill: { backgroundColor: colors.mint, height: '100%', borderRadius: 3 },
  catalogText: { color: colors.onMint },
  catalog: { flexDirection: 'row', justifyContent: 'center', alignItems: 'center', gap: 7, minHeight: 44,
    backgroundColor: colors.mint, borderRadius: 14, marginTop: 'auto' },
  link: { color: colors.navy, fontSize: 13, fontWeight: '800' },
  banner: { flexDirection: 'row', alignItems: 'center', gap: 12, backgroundColor: colors.subtle,
    borderColor: colors.line, borderWidth: 1, borderRadius: 16, padding: 12 },
  bannerIcon: { width: 44, height: 44, alignItems: 'center', justifyContent: 'center', borderRadius: 12, backgroundColor: colors.mint },
  segment: { flexDirection: 'row', backgroundColor: colors.subtle, borderRadius: 14, padding: 4, gap: 4 },
  segmentItem: { flex: 1, flexDirection: 'row', alignItems: 'center', justifyContent: 'center', minHeight: 44, gap: 5, padding: 4, borderRadius: 11 },
  segmentSelected: { backgroundColor: colors.panel },
  segmentLabel: { color: colors.muted, fontSize: 13, fontWeight: '700', flexShrink: 1 },
  filters: { gap: 6 },
  chip: { minHeight: 44, paddingHorizontal: 12, justifyContent: 'center', borderRadius: 24, backgroundColor: colors.panel, borderWidth: 1, borderColor: colors.line },
  chipSelected: { backgroundColor: colors.primary, borderColor: colors.primary },
  chipText: { color: colors.onPrimary },
  ticket: { backgroundColor: colors.panel, borderColor: colors.line, borderWidth: 1, borderRadius: 20, overflow: 'hidden' },
  ticketHead: { flexDirection: 'row', alignItems: 'flex-start', gap: 12, padding: 14 },
  badge: { color: colors.muted, backgroundColor: colors.subtle, borderRadius: 10, paddingHorizontal: 7, paddingVertical: 3, fontSize: 11, fontWeight: '700' },
  badgeActive: { color: colors.onMint, backgroundColor: colors.mint },
  perforation: { justifyContent: 'center', height: 16, paddingHorizontal: 15 },
  dash: { borderTopWidth: 1, borderStyle: 'dashed', borderColor: colors.line },
  notch: { position: 'absolute', top: 0, width: 16, height: 16, borderRadius: 8, backgroundColor: colors.background },
  notchStart: { left: -8 },
  notchEnd: { right: -8 },
  ticketFoot: { flexDirection: 'row', alignItems: 'center', gap: 8, paddingHorizontal: 14, paddingTop: 5, paddingBottom: 12 },
}));
