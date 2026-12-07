import { createThemedStyles, useBenefyTheme } from '../theme';
import MaterialIcons from '@expo/vector-icons/MaterialIcons';
import { router, useLocalSearchParams, useSegments } from 'expo-router';
import * as Crypto from 'expo-crypto';
import { useCallback, useDeferredValue, useState } from 'react';
import { Alert, Image, Pressable, RefreshControl, StyleSheet, Text, TextInput, View } from 'react-native';

import { BusinessMark } from '../components/BusinessMark';
import { CouponCatalogCard } from '../components/CouponCatalogCard';
import { CouponDetailPanel } from '../components/CouponDetailPanel';
import { CouponBanner } from '../components/CouponBanner';
import { responsiveStyles, useWideLayout } from '../components/responsive';
import HomeDashboard, { type HomeBusiness } from '../components/HomeDashboard';
import { useAuth } from '../auth/AuthContext';
import {
  useAdquirirCuponMutation,
  useBilleteraQuery,
  useCatalogoQuery,
  useDirectorioQuery,
  useNotificacionesQuery,
  usePerfilQuery,
} from './queries';
import type { NegocioDirectorio, RecompensaAliada, RecompensaCatalogo } from '../lib/api';
import { ApiError } from '../lib/api';
import { estadoRecompensa } from '../lib/loyalty';
import { Button, Card, Copy, Heading, Notice, Screen, Skeleton, useUiStyles } from './ui';

export function HomeScreen() {
  const { colors } = useBenefyTheme();
  const homeStyles = useHomeStyles();
  const styles = useUiStyles();
  const { user } = useAuth();
  const perfil = usePerfilQuery();
  const billetera = useBilleteraQuery();
  const notificaciones = useNotificacionesQuery();
  const unread = notificaciones.data?.filter(item => !item.leida).length ?? 0;

  const businesses: HomeBusiness[] = [];
  const porNegocio = new Map<number, HomeBusiness>();
  for (const saldo of billetera.data?.saldos ?? []) {
    porNegocio.set(saldo.negocio, {
      id: saldo.negocio,
      nombre: saldo.negocio_nombre || `Negocio #${saldo.negocio}`,
      categoria: 'Programa de lealtad',
      logo_url: saldo.negocio_logo_url,
      puntos: saldo.saldo_actual,
      meta: null,
      sellos: 0,
      listo: false,
    });
  }
  for (const tarjeta of billetera.data?.tarjetas ?? []) {
    const actual = porNegocio.get(tarjeta.negocio);
    if (actual) {
      actual.meta = tarjeta.meta;
      actual.sellos = tarjeta.sellos_actuales;
      actual.listo = tarjeta.sellos_actuales >= tarjeta.meta;
    } else {
      porNegocio.set(tarjeta.negocio, {
        id: tarjeta.negocio,
        nombre: tarjeta.negocio_nombre || `Negocio #${tarjeta.negocio}`,
        categoria: 'Programa de lealtad',
        logo_url: tarjeta.negocio_logo_url,
        puntos: 0,
        meta: tarjeta.meta,
        sellos: tarjeta.sellos_actuales,
        listo: tarjeta.sellos_actuales >= tarjeta.meta,
      });
    }
  }
  businesses.push(...porNegocio.values());
  const totalPuntos = businesses.reduce((total, item) => total + item.puntos, 0);
  const readyRewards = businesses.filter(item => item.listo).length;

  if (perfil.isLoading || billetera.isLoading) {
    return <Screen title="Benefy" tabs expanded headerLeading={<BenefyHeaderLogo />}><Skeleton /></Screen>;
  }

  if (perfil.isError || billetera.isError) {
    return <Screen title="Benefy" tabs expanded headerLeading={<BenefyHeaderLogo />}>
      <Notice title="No se pudo cargar tu cuenta" message="Revisa tu conexión e intenta de nuevo."
        retry={() => { void perfil.refetch(); void billetera.refetch(); }} />
    </Screen>;
  }

  return <Screen title="Benefy" tabs expanded headerLeading={<BenefyHeaderLogo />} headerActions={<>
    <Pressable accessibilityRole="button" accessibilityLabel="Historial de movimientos"
      onPress={() => router.navigate('/(tabs)/(home)/history')} style={({ pressed }) => [homeStyles.headerButton, pressed && styles.dim]}>
      <MaterialIcons name="history" size={22} color={colors.navy} />
    </Pressable>
    <Pressable accessibilityRole="button" accessibilityLabel={`Notificaciones, ${unread} sin leer`}
      onPress={() => router.navigate('/(tabs)/(home)/notifications')} style={({ pressed }) => [homeStyles.headerButton, pressed && styles.dim]}>
      <MaterialIcons name="notifications-none" size={22} color={colors.navy} />
      {unread > 0 && <View style={homeStyles.unreadDot} />}
    </Pressable>
  </>} scroll={{
    refreshControl: <RefreshControl refreshing={billetera.isFetching || perfil.isFetching}
      onRefresh={() => { void perfil.refetch(); void billetera.refetch(); void notificaciones.refetch(); }}
      tintColor={colors.green} colors={[colors.green]} progressBackgroundColor={colors.panel} />,
  }}>
    <HomeDashboard
      name={perfil.data?.nombre || user?.email?.split('@')[0] || 'Benefy'}
      points={totalPuntos}
      businesses={businesses}
      readyRewards={readyRewards}
      onBusiness={id => router.push({ pathname: '/business/[id]', params: { id: String(id) } })}
      onDynamics={() => router.push('/(tabs)/(home)/dynamics')}
      onCoupons={() => router.push('/(tabs)/(home)/coupons')}
      onScan={() => router.navigate('/register')}
      onExplore={() => router.push('/explore')}
    />
  </Screen>;
}

function BenefyHeaderLogo() {
  const styles = useHomeStyles();
  return <Image source={require('../../assets/LogoR.png')} style={styles.brandLogo} resizeMode="contain" />;
}

const useHomeStyles = createThemedStyles(colors => StyleSheet.create({
  brandLogo: { width: 42, height: 32 },
  headerButton: { width: 44, height: 44, alignItems: 'center', justifyContent: 'center' },
  unreadDot: { position: 'absolute', top: 10, right: 10, width: 8, height: 8, borderRadius: 4, backgroundColor: colors.mint },
}));

export function ExploreScreen() {
  const { colors } = useBenefyTheme();
  const styles = useUiStyles();
  const wide = useWideLayout();
  const [query, setQuery] = useState('');
  const deferredQuery = useDeferredValue(query);
  const [category, setCategory] = useState<number>();
  const directorio = useDirectorioQuery(deferredQuery.trim(), category);
  const categories = Array.from(new Map(
    directorio.negocios.map(item => [item.categoria.id, item.categoria]),
  ).values());

  return <Screen title="Explorar negocios" subtitle="Descubre comercios activos de Benefy" expanded scroll={{
    refreshControl: <RefreshControl refreshing={directorio.isRefetching}
      onRefresh={() => void directorio.refetch()} tintColor={colors.green} colors={[colors.green]}
      progressBackgroundColor={colors.panel} />,
  }}>
    <TextInput accessibilityLabel="Buscar negocios" placeholder="Buscar por nombre, dirección o sucursal"
      placeholderTextColor={colors.muted} value={query} onChangeText={setQuery}
      style={styles.field} autoCapitalize="none" />
    <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 6 }}>
      <Pressable accessibilityRole="button" accessibilityState={{ selected: category === undefined }}
        onPress={() => setCategory(undefined)}
        style={{ minHeight: 44, justifyContent: 'center', paddingHorizontal: 12, borderRadius: 22,
          backgroundColor: category === undefined ? colors.mint : colors.subtle }}>
        <Text style={{ color: category === undefined ? colors.onMint : colors.navy, fontWeight: '700' }}>Todas</Text>
      </Pressable>
      {categories.map(item => <Pressable key={item.id} accessibilityRole="button"
        accessibilityState={{ selected: category === item.id }} onPress={() => setCategory(item.id)}
        style={{ minHeight: 44, justifyContent: 'center', paddingHorizontal: 12, borderRadius: 22,
          backgroundColor: category === item.id ? colors.mint : colors.subtle }}>
        <Text style={{ color: category === item.id ? colors.onMint : colors.navy, fontWeight: '700' }}>{item.nombre}</Text>
      </Pressable>)}
    </View>

    {directorio.isLoading && <Skeleton />}
    {directorio.isError && <Notice title="No se pudo cargar el directorio"
      retry={() => void directorio.refetch()} />}
    {!directorio.isLoading && !directorio.isError && directorio.negocios.length === 0 &&
      <Notice title="No encontramos negocios" message="Prueba con otro término o categoría." />}

    {directorio.negocios.length > 0 && <View style={wide ? responsiveStyles.grid : directoryStyles.list}>
      {directorio.negocios.map(negocio => <BusinessCard key={negocio.id} negocio={negocio} wide={wide} />)}
    </View>}

    {directorio.cargarMas && <Button label={directorio.isFetchingNextPage ? 'Cargando…' : 'Cargar más negocios'}
      disabled={directorio.isFetchingNextPage} onPress={() => void directorio.cargarMas?.()} />}
    {!directorio.cargarMas && directorio.negocios.length > 0 &&
      <Copy>{directorio.total} negocio{directorio.total === 1 ? '' : 's'} encontrado{directorio.total === 1 ? '' : 's'}</Copy>}
  </Screen>;
}

const directoryStyles = StyleSheet.create({
  list: { gap: 14 },
});

function BusinessCard({ negocio, wide }: { negocio: NegocioDirectorio; wide: boolean }) {
  const styles = useUiStyles();
  return <Pressable accessibilityRole="button" accessibilityHint="Abre el detalle del negocio"
    accessibilityLabel={`${negocio.nombre}, ${negocio.categoria.nombre}`}
    onPress={() => router.push({ pathname: '/business/[id]', params: { id: String(negocio.id) } })}
    style={({ pressed }) => [styles.card, wide && responsiveStyles.gridItem, pressed && styles.dim]}>
    <View style={{ flexDirection: 'row', alignItems: 'center', gap: 12 }}>
      <BusinessMark nombre={negocio.nombre} logoUrl={negocio.logo_url} size={52} />
      <View style={styles.flex}>
        <Heading>{negocio.nombre}</Heading>
        <Copy>{negocio.categoria.nombre}</Copy>
        <Copy>{negocio.direccion}</Copy>
        <Copy>{negocio.sucursales.length} sucursal{negocio.sucursales.length === 1 ? '' : 'es'} activa{negocio.sucursales.length === 1 ? '' : 's'}</Copy>
      </View>
      <MaterialIcons name="chevron-right" size={22} color="#626A71" />
    </View>
    {negocio.descripcion ? <Copy>{negocio.descripcion}</Copy> : null}
  </Pressable>;
}

function recompensaAliadaVista(recompensa: RecompensaAliada, fuenteNombre: string): RecompensaCatalogo {
  return {
    id: recompensa.id,
    titulo: recompensa.titulo,
    descripcion: recompensa.descripcion,
    tipo: recompensa.tipo,
    descuento: recompensa.descuento,
    costo_desbloqueo: recompensa.costo_desbloqueo,
    terminos_condiciones: recompensa.terminos_condiciones,
    fecha_expiracion: recompensa.fecha_expiracion,
    vigencia_dias: recompensa.vigencia_dias,
    cantidad_disponible: recompensa.cantidad_disponible,
    negocio: recompensa.negocio_canje.id,
    alianza: null,
    negocio_nombre: recompensa.emisor.nombre,
    negocio_logo_url: recompensa.emisor.logo_url,
    negocio_banner_url: null,
    es_alianza: true,
    modalidad_alianza: recompensa.modalidad,
    negocio_puntos: recompensa.negocio_puntos,
    negocio_canje: recompensa.negocio_canje,
    frecuencia_texto: recompensa.frecuencia_texto,
    fuente_nombre: fuenteNombre,
    estado_disponibilidad: recompensa.estado_disponibilidad,
  };
}

export function BusinessScreen() {
  const { colors } = useBenefyTheme();
  const styles = useUiStyles();
  const { id } = useLocalSearchParams<{ id?: string }>();
  const negocioId = Number(id);
  const catalogo = useCatalogoQuery(Number.isFinite(negocioId) ? negocioId : undefined);
  const { data } = catalogo;

  if (catalogo.isLoading) return <Screen title="Detalle del negocio"><Skeleton /></Screen>;
  if (catalogo.isError || !data) {
    return <Screen title="Detalle del negocio">
      <Notice title="No se pudo cargar el negocio" retry={() => void catalogo.refetch()} />
    </Screen>;
  }
  const negocio = data.negocio;
  return <Screen title="Detalle del negocio" subtitle={negocio.nombre}>
    <View style={{ backgroundColor: colors.brand, borderRadius: 20, padding: 18, gap: 10 }}>
      <View style={{ flexDirection: 'row', alignItems: 'center', gap: 12 }}>
        <BusinessMark nombre={negocio.nombre} logoUrl={negocio.logo_url} size={64} />
        <View style={styles.flex}>
          <Text accessibilityRole="header" style={{ color: colors.onBrand, fontSize: 24, fontWeight: '800' }}>{negocio.nombre}</Text>
          <Text style={{ color: colors.mint }}>{negocio.categoria.nombre}</Text>
        </View>
      </View>
      <Text style={{ color: colors.onBrand }}>{negocio.descripcion}</Text>
      <Text style={{ color: colors.mint }}>{negocio.direccion}</Text>
      {negocio.telefono && <Text style={{ color: colors.mint }}>{negocio.telefono}</Text>}
    </View>
    <Card>
      <Heading>Sucursales activas</Heading>
      {data.sucursales.length === 0 && <Copy>No hay sucursales publicadas.</Copy>}
      {data.sucursales.map(sucursal => <Copy key={sucursal.id}>{sucursal.nombre} · {sucursal.direccion}, {sucursal.ciudad}</Copy>)}
    </Card>
    <Card>
      <Heading>Recompensas propias del negocio</Heading>
      {data.recompensas.length === 0 && <Copy>Este negocio no tiene recompensas disponibles por ahora.</Copy>}
      {data.recompensas.slice(0, 4).map(recompensa => <Copy key={recompensa.id}>
        {recompensa.titulo} · {recompensa.costo_desbloqueo} pts
      </Copy>)}
      <Button label="Ver tienda de cupones" icon="redeem"
        onPress={() => router.push({ pathname: '/(tabs)/(home)/shop/[id]', params: { id: String(negocio.id) } })} />
    </Card>
    <Card>
      <Heading>Beneficios de negocios aliados</Heading>
      <Copy>Beneficios que puedes obtener por visitar este negocio o con los puntos que tienes aquí.</Copy>
      {(() => {
        const aliadas = data.recompensas_aliadas ?? [];
        const porVisita = aliadas.filter(item => item.modalidad === 'visita');
        const conPuntos = aliadas.filter(item => item.modalidad === 'puntos');
        if (aliadas.length === 0) return <Copy>Este negocio aún no tiene beneficios de aliados.</Copy>;
        return <>
          <Copy>Por visitar: {porVisita.length} · Con tus puntos: {conPuntos.length}</Copy>
          {porVisita.slice(0, 2).map(item => <Copy key={`visita-${item.id}`}>
            {item.emisor.nombre}: {item.titulo} · se obtiene al visitar este negocio
          </Copy>)}
          {conPuntos.slice(0, 2).map(item => <Copy key={`puntos-${item.id}`}>
            {item.emisor.nombre}: {item.titulo} · {item.costo_desbloqueo} puntos de {negocio.nombre}
          </Copy>)}
        </>;
      })()}
      <Button label="Ver beneficios de aliados" icon="handshake" kind="quiet"
        onPress={() => router.push({ pathname: '/business-allies/[id]', params: { id: String(negocio.id) } })} />
      <Button label="Mis cupones de este negocio" kind="quiet" icon="confirmation-number"
        onPress={() => router.push({ pathname: '/business-coupons/[id]', params: { id: String(negocio.id) } })} />
    </Card>
  </Screen>;
}

export function ShopScreen() {
  return <RewardCatalog />;
}

export function BusinessAlliesScreen() {
  return <RewardCatalog alliesOnly />;
}

function RewardCatalog({ alliesOnly = false }: { alliesOnly?: boolean }) {
  const { colors } = useBenefyTheme();
  const styles = useUiStyles();
  const wide = useWideLayout();
  const [selection, setSelection] = useState<{ businessId: number; reward: RecompensaCatalogo }>();
  const closeCoupon = useCallback(() => setSelection(undefined), []);
  const params = useLocalSearchParams<{ id?: string }>();
  const negocioId = Number(params.id);
  const catalogo = useCatalogoQuery(Number.isFinite(negocioId) ? negocioId : undefined);
  const billetera = useBilleteraQuery();
  const puntos = billetera.data?.saldos.find(item => item.negocio === negocioId)?.saldo_actual ?? 0;
  const negocioNombre = catalogo.data?.negocio.nombre ?? 'este negocio';
  const items = alliesOnly
    ? (catalogo.data?.recompensas_aliadas ?? []).map(item => recompensaAliadaVista(item, negocioNombre))
    : (catalogo.data?.recompensas ?? []);
  const porVisita = items.filter(item => item.modalidad_alianza === 'visita');
  const conPuntos = items.filter(item => item.modalidad_alianza === 'puntos');
  const selected = selection?.businessId === negocioId
    ? items.find(item => item.id === selection.reward.id) ?? selection.reward
    : undefined;

  if (catalogo.isLoading || billetera.isLoading) return <Screen title="Tienda de cupones"><Skeleton /></Screen>;
  if (catalogo.isError || billetera.isError) return <Screen title="Tienda de cupones">
    <Notice title="No se pudo cargar la tienda" retry={() => { void catalogo.refetch(); void billetera.refetch(); }} />
  </Screen>;
  const negocio = catalogo.data?.negocio;
  return <View style={styles.flex}>
    <View style={styles.flex} accessibilityElementsHidden={!!selected}
      importantForAccessibility={selected ? 'no-hide-descendants' : 'auto'}>
      <Screen title={alliesOnly ? 'Beneficios de aliados' : 'Tienda de cupones'} subtitle={negocio?.nombre} expanded>
        <View style={{ flexDirection: 'row', alignItems: 'center', gap: 8, backgroundColor: colors.brand,
          padding: 16, borderRadius: 18 }}>
          <MaterialIcons name="account-balance-wallet" size={24} color={colors.mint} />
          <View style={styles.flex}>
            <Copy>{alliesOnly ? `Tus puntos en ${negocioNombre}` : 'Saldo disponible'}</Copy>
            <Text style={{ color: colors.onBrand, fontSize: 26, fontWeight: '800' }}>{puntos} pts</Text>
          </View>
        </View>
        {alliesOnly ? <>
          {items.length === 0 && <Notice title="No hay beneficios de aliados activos" />}
          {porVisita.length > 0 && <Heading>Por visitar {negocioNombre}</Heading>}
          {porVisita.length > 0 && <View style={wide ? responsiveStyles.grid : directoryStyles.list}>
            {porVisita.map(item => <CouponCatalogCard key={item.id}
              reward={item} balance={puntos} businessName={item.negocio_nombre || 'Aliado'}
              fuenteNombre={negocioNombre} bannerUrl={null} wide={wide}
              onPress={() => setSelection({ businessId: negocioId, reward: item })} />)}
          </View>}
          {conPuntos.length > 0 && <Heading>Con tus puntos de {negocioNombre}</Heading>}
          {conPuntos.length > 0 && <View style={wide ? responsiveStyles.grid : directoryStyles.list}>
            {conPuntos.map(item => <CouponCatalogCard key={item.id}
              reward={item} balance={puntos} businessName={item.negocio_nombre || 'Aliado'}
              fuenteNombre={negocioNombre} bannerUrl={null} wide={wide}
              onPress={() => setSelection({ businessId: negocioId, reward: item })} />)}
          </View>}
        </> : <>
          {items.length === 0 && <Notice title="No hay recompensas disponibles" />}
          {items.length > 0 && <View style={wide ? responsiveStyles.grid : directoryStyles.list}>
            {items.map(item => <CouponCatalogCard key={item.id}
              reward={item} balance={puntos} businessName={item.negocio_nombre || negocio?.nombre || 'Benefy'}
              bannerUrl={negocio?.banner_url} wide={wide}
              onPress={() => setSelection({ businessId: negocioId, reward: item })} />)}
          </View>}
        </>}
      </Screen>
    </View>
    {selected && <RewardDetail key={selected.id} reward={selected} puntos={puntos}
      panel={{ wide, onClose: closeCoupon }} />}
  </View>;
}

export function RewardScreen() {
  const params = useLocalSearchParams<{ id?: string; negocio?: string }>();
  const negocioId = Number(params.negocio);
  const rewardId = Number(params.id);
  const catalogo = useCatalogoQuery(Number.isFinite(negocioId) ? negocioId : undefined);
  const billetera = useBilleteraQuery();
  const puntos = billetera.data?.saldos.find(item => item.negocio === negocioId)?.saldo_actual ?? 0;
  const reward = catalogo.data?.recompensas.find(item => item.id === rewardId);

  if (catalogo.isLoading) return <Screen title="Detalle de recompensa"><Skeleton /></Screen>;
  if (catalogo.isError || !reward) {
    return <Screen title="Detalle de recompensa">
      <Notice title="Recompensa no disponible" retry={() => void catalogo.refetch()} />
    </Screen>;
  }
  return <RewardDetail reward={reward} puntos={puntos} />;
}

function RewardDetail({ reward, puntos, panel }: {
  reward: RecompensaCatalogo;
  puntos: number;
  panel?: { wide: boolean; onClose: () => void };
}) {
  const detailStyles = useRewardDetailStyles();
  const segments = useSegments();
  const adquirir = useAdquirirCuponMutation();
  const obtained = adquirir.data?.cupon;
  const [error, setError] = useState('');
  // La clave se conserva mientras el componente viva: un reintento tras un
  // timeout reutiliza la misma clave y el backend no cobra ni emite dos veces.
  const [clave] = useState(() => Crypto.randomUUID());
  const esVisita = reward.modalidad_alianza === 'visita';
  const esPuntosAliado = reward.modalidad_alianza === 'puntos';
  const fuenteNombre = reward.negocio_puntos?.nombre || reward.fuente_nombre || 'el negocio';
  const emisorNombre = reward.negocio_nombre || 'el negocio emisor';
  const status = estadoRecompensa(reward, puntos);
  const disponible = !esVisita && status === 'Disponible';
  const cost = reward.costo_desbloqueo;
  const faltantes = Math.max(0, cost - puntos);
  const bloqueado = !esVisita && faltantes > 0 && status !== 'Vencida' && status !== 'Agotada';
  const progreso = cost > 0 ? Math.min(cost, Math.max(0, puntos)) : 0;
  const validity = reward.vigencia_dias
    ? `Vigencia: ${reward.vigencia_dias} días desde que lo obtienes`
    : reward.fecha_expiracion
      ? `Vigente hasta ${new Date(reward.fecha_expiracion).toLocaleDateString('es-MX')}`
      : null;

  const confirmar = () => {
    if (obtained || !disponible || adquirir.isPending) return;
    Alert.alert(
      'Obtener cupón',
      esPuntosAliado
        ? `Usarás ${cost} puntos de ${fuenteNombre}. Tu saldo ahí quedará en ${Math.max(0, puntos - cost)}. El cupón se canjea en ${emisorNombre}.`
        : `Gastarás ${cost} puntos. Tu saldo quedará en ${Math.max(0, puntos - cost)}.`,
      [
        { text: 'Cancelar', style: 'cancel' },
        { text: 'Confirmar', onPress: () => {
          setError('');
          adquirir.mutate(
            { recompensa: reward.id, clave },
            {
              onError: err => {
                if (err instanceof ApiError) setError(err.message);
                else setError('No se pudo adquirir el cupón. Intenta de nuevo.');
              },
            },
          );
        } },
      ],
    );
  };

  const footer = <View style={detailStyles.footer}>
    {obtained ? <Button label="Ver mi cupón" icon="confirmation-number" onPress={() => {
      panel?.onClose();
      router.push({
        pathname: segments.includes('(wallet)') ? '/(tabs)/(wallet)/coupons' : '/(tabs)/(home)/coupons',
        params: { coupon: obtained.uuid },
      });
    }} /> : esVisita
      ? <Text style={detailStyles.footerMessage}>
        Se obtiene al visitar {fuenteNombre}. No cuesta puntos.
      </Text>
      : disponible || adquirir.isPending
        ? <Button label={adquirir.isPending ? 'Adquiriendo…' : `Obtener cupón por ${cost} pts`}
          icon="redeem" disabled={adquirir.isPending} onPress={confirmar} />
        : <Text style={[detailStyles.footerMessage, bloqueado && detailStyles.missing]}>
          {bloqueado ? `Te faltan ${faltantes} ${faltantes === 1 ? 'punto' : 'puntos'} para obtenerlo` : status}
        </Text>}
  </View>;
  const detail = <View style={detailStyles.content}>
    <CouponBanner url={reward.negocio_banner_url} />
    <View style={detailStyles.hero}>
      <Text accessibilityRole="header" style={detailStyles.rewardTitle}>{reward.titulo}</Text>
      {reward.es_alianza && <Copy>Beneficio de {emisorNombre}</Copy>}
      {validity && !obtained && <Copy>{validity}</Copy>}
      {obtained && <Text accessibilityLiveRegion="polite" style={detailStyles.progressStatus}>Cupón obtenido</Text>}
    </View>
    {esVisita ? <View style={detailStyles.conditions}>
      <Heading>Así lo obtienes</Heading>
      <Copy>Registra una visita válida en {fuenteNombre} y este cupón aparecerá en tu cartera.</Copy>
      <Copy>Se canjea en {emisorNombre}. No se descuentan puntos.</Copy>
      {reward.frecuencia_texto ? <Copy>{reward.frecuencia_texto}.</Copy> : null}
    </View> : null}
    {esPuntosAliado ? <View style={detailStyles.conditions}>
      <Heading>Puntos y canje</Heading>
      <Copy>Usarás {cost} puntos de {fuenteNombre}.</Copy>
      <Copy>El cupón se canjea en {emisorNombre}.</Copy>
      {reward.frecuencia_texto ? <Copy>{reward.frecuencia_texto}.</Copy> : null}
    </View> : null}
    {!obtained && !esVisita && cost > 0 && <View style={detailStyles.progress}>
      <View style={detailStyles.progressRow}>
        <Copy>{esPuntosAliado ? `Tus puntos en ${fuenteNombre}` : 'Tu progreso'}</Copy>
        <Text style={detailStyles.progressTotal}>
          <Text style={detailStyles.progressPoints}>{puntos}</Text> / {cost} pts
        </Text>
      </View>
      <View style={detailStyles.progressTrack} accessibilityRole="progressbar"
        accessibilityLabel="Tu progreso" accessibilityValue={{ min: 0, max: cost, now: progreso }}>
        <View style={[detailStyles.progressFill, { width: `${progreso / cost * 100}%` }]} />
      </View>
      {disponible && <Text style={detailStyles.progressStatus}>Tienes los puntos necesarios</Text>}
    </View>}
    {(!!reward.descripcion || !!reward.terminos_condiciones) && <View style={detailStyles.conditions}>
      {!!reward.descripcion && <Copy>{reward.descripcion}</Copy>}
      {!!reward.terminos_condiciones && <View style={detailStyles.conditions}>
        <Heading>Condiciones</Heading>
        <Copy>{reward.terminos_condiciones}</Copy>
      </View>}
    </View>}
    {error !== '' && <Text accessibilityRole="alert" style={detailStyles.error}>{error}</Text>}
  </View>;

  if (panel) return <CouponDetailPanel {...panel} footer={footer}>
    {detail}
  </CouponDetailPanel>;

  return <Screen title="Detalle del cupón" footer={footer}>
    {detail}
    <Button label="Volver a la tienda" kind="quiet" onPress={() => router.back()} />
  </Screen>;
}

const useRewardDetailStyles = createThemedStyles(colors => StyleSheet.create({
  content: { gap: 24 },
  hero: { alignItems: 'center', gap: 6, paddingHorizontal: 12 },
  rewardTitle: { color: colors.navy, fontSize: 28, fontWeight: '800', textAlign: 'center' },
  progress: { gap: 8, paddingHorizontal: 12 },
  progressRow: { flexDirection: 'row', flexWrap: 'wrap', justifyContent: 'space-between', alignItems: 'baseline', gap: 8 },
  progressTotal: { color: colors.muted, fontSize: 15 },
  progressPoints: { color: colors.navy, fontSize: 22, fontWeight: '800' },
  progressTrack: { height: 10, backgroundColor: colors.subtle, borderRadius: 5, overflow: 'hidden' },
  progressFill: { height: '100%', backgroundColor: colors.green, borderRadius: 5 },
  progressStatus: { color: colors.green, fontSize: 14, fontWeight: '700' },
  missing: { color: colors.dangerText },
  conditions: { gap: 6, paddingHorizontal: 2 },
  footer: { paddingHorizontal: 16, paddingVertical: 12, backgroundColor: colors.panel,
    borderTopWidth: 1, borderTopColor: colors.line },
  footerMessage: { color: colors.muted, fontSize: 16, fontWeight: '700', textAlign: 'center', paddingVertical: 8 },
  error: { color: colors.dangerText, backgroundColor: colors.subtle, padding: 10, borderRadius: 10 },
}));
