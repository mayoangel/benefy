import { createThemedStyles, useBenefyTheme } from '../theme';
import MaterialIcons from '@expo/vector-icons/MaterialIcons';
import { useRouter, useSegments } from 'expo-router';
import { useEffect, useState, type ReactNode } from 'react';
import { Animated, Pressable, ScrollView, StyleSheet, Text, View, type ScrollViewProps } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { useWideLayout } from '../components/responsive';

export function Screen({ title, subtitle, children, tabs = false, scroll, header, headerLeading, headerActions, footer, expanded = false }: {
  title: string; subtitle?: string; children: ReactNode; tabs?: boolean;
  scroll?: Pick<ScrollViewProps, 'refreshControl'>; header?: ReactNode;
  headerLeading?: ReactNode; headerActions?: ReactNode;
  footer?: ReactNode;
  expanded?: boolean;
}) {
  const styles = useUiStyles();
  const router = useRouter();
  const segments = useSegments();
  const wide = useWideLayout();
  const contentWidth = expanded ? styles.expandedContent : styles.standardContent;
  return (
    <SafeAreaView style={styles.screen} edges={segments[0] === '(tabs)' ? ['left', 'right'] : ['bottom', 'left', 'right']}>
      <SafeAreaView edges={['top']} style={styles.headerSafeArea}>
        <View style={[styles.header, wide && styles.centeredContent, wide && contentWidth]}>
          {!tabs && <Button label="‹" accessibilityLabel="Volver" onPress={() => router.canGoBack() ? router.back() : router.replace('/')} kind="quiet" />}
          {headerLeading}
          <View style={styles.flex}>
            <Text accessibilityRole="header" style={styles.title}>{title}</Text>
            {subtitle && <Text style={styles.muted}>{subtitle}</Text>}
          </View>
          {headerActions}
        </View>
      </SafeAreaView>
      {header}
      <ScrollView {...scroll} keyboardDismissMode="on-drag" keyboardShouldPersistTaps="handled"
        contentContainerStyle={[styles.body, wide && contentWidth]}>
        {children}
      </ScrollView>
      {footer && (wide
        ? <View style={[styles.centeredContent, contentWidth]}>{footer}</View>
        : footer)}
    </SafeAreaView>
  );
}

export function Button({ label, onPress, disabled, accessibilityLabel, icon, kind = 'primary' }: {
  label: string; onPress: () => void; disabled?: boolean; accessibilityLabel?: string;
  icon?: React.ComponentProps<typeof MaterialIcons>['name'];
  kind?: 'primary' | 'quiet' | 'danger';
}) {
  const { colors } = useBenefyTheme();
  const styles = useUiStyles();
  return (
    <Pressable accessibilityRole="button" accessibilityLabel={accessibilityLabel}
      accessibilityState={{ disabled }} disabled={disabled} onPress={onPress}
      style={({ pressed }) => [styles.button, styles[kind], icon && styles.iconButton, (pressed || disabled) && styles.dim]}>
      {icon && <MaterialIcons name={icon} size={20} color={kind === 'quiet' ? colors.navy : kind === 'danger' ? colors.onDanger : colors.onPrimary} />}
      <Text style={[styles.buttonText, kind === 'quiet' && styles.quietText, kind === 'danger' && styles.dangerText]}>{label}</Text>
    </Pressable>
  );
}

export function Card({ children }: { children: ReactNode }) {
  const styles = useUiStyles();
  return <View style={styles.card}>{children}</View>;
}

export function Heading({ children }: { children: ReactNode }) {
  const styles = useUiStyles();
  return <Text accessibilityRole="header" style={styles.heading}>{children}</Text>;
}

export function Copy({ children }: { children: ReactNode }) {
  const styles = useUiStyles();
  return <Text style={styles.muted}>{children}</Text>;
}

export function Row({ children }: { children: ReactNode }) {
  const styles = useUiStyles();
  return <View style={styles.row}>{children}</View>;
}

export function Choice<T extends string>({ values, value, onChange }: {
  values: readonly T[]; value: T; onChange: (value: T) => void;
}) {
  const styles = useUiStyles();
  return <Row>{values.map(option => (
    <Pressable key={option} accessibilityRole="button" accessibilityState={{ selected: value === option }}
      onPress={() => onChange(option)} style={[styles.choice, value === option && styles.selected]}>
      <Text style={[styles.quietText, value === option && styles.selectedText]}>{option}</Text>
    </Pressable>
  ))}</Row>;
}

export function Notice({ title, message, retry }: { title: string; message?: string; retry?: () => void }) {
  const { colors } = useBenefyTheme();
  const styles = useUiStyles();
  return <Card>
    <View style={styles.noticeRow}>
      <View style={styles.noticeIcon}>
        <MaterialIcons name="info-outline" size={20} color={colors.navy} />
      </View>
      <View style={styles.flex}>
        <Heading>{title}</Heading>
        {message && <Copy>{message}</Copy>}
      </View>
    </View>
    {retry && <Button label="Reintentar" onPress={retry} />}
  </Card>;
}

export function Skeleton() {
  const styles = useUiStyles();
  const [opacity] = useState(() => new Animated.Value(0.6));
  useEffect(() => {
    const pulse = Animated.loop(Animated.sequence([
      Animated.timing(opacity, { toValue: 1, duration: 700, useNativeDriver: true }),
      Animated.timing(opacity, { toValue: 0.6, duration: 700, useNativeDriver: true }),
    ]));
    pulse.start();
    return () => pulse.stop();
  }, [opacity]);
  return <View accessibilityLabel="Cargando" accessibilityState={{ busy: true }} style={styles.skeletons}>
    {[1, 2, 3].map(item => <Animated.View key={item} style={[styles.skeleton, { opacity }]} />)}
  </View>;
}

export const useUiStyles = createThemedStyles(colors => StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.background },
  headerSafeArea: { backgroundColor: colors.panel },
  header: { minHeight: 64, paddingHorizontal: 18, flexDirection: 'row', alignItems: 'center', gap: 10,
    backgroundColor: colors.panel, borderBottomWidth: StyleSheet.hairlineWidth, borderBottomColor: colors.line },
  flex: { flex: 1 },
  title: { color: colors.navy, fontSize: 24, fontWeight: '800', letterSpacing: -0.4, lineHeight: 30 },
  heading: { color: colors.navy, fontSize: 17, fontWeight: '800' },
  muted: { color: colors.muted, fontSize: 14, lineHeight: 21 },
  body: { gap: 16, padding: 20, paddingBottom: 28, width: '100%', maxWidth: 720, alignSelf: 'center' },
  centeredContent: { width: '100%', alignSelf: 'center' },
  standardContent: { maxWidth: 720 },
  expandedContent: { maxWidth: 1120 },
  card: { backgroundColor: colors.panel, borderColor: colors.line, borderWidth: 1, padding: 16, borderRadius: 18, gap: 10 },
  row: { flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', gap: 8 },
  iconButton: { flexDirection: 'row', gap: 8 },
  button: { minHeight: 48, paddingHorizontal: 16, paddingVertical: 10, justifyContent: 'center', alignItems: 'center', borderRadius: 14 },
  primary: { backgroundColor: colors.primary },
  quiet: { backgroundColor: colors.subtle },
  danger: { backgroundColor: colors.danger },
  dim: { opacity: 0.55 },
  noticeRow: { flexDirection: 'row', alignItems: 'flex-start', gap: 10 },
  noticeIcon: { width: 34, height: 34, borderRadius: 10, backgroundColor: colors.subtle,
    alignItems: 'center', justifyContent: 'center' },
  buttonText: { color: colors.onPrimary, fontSize: 15, fontWeight: '800', textAlign: 'center' },
  dangerText: { color: colors.onDanger },
  quietText: { color: colors.navy, fontSize: 15, fontWeight: '800' },
  choice: { backgroundColor: colors.subtle, padding: 12, minHeight: 46, justifyContent: 'center', borderRadius: 12 },
  selected: { backgroundColor: colors.mint },
  selectedText: { color: colors.onMint },
  skeletons: { gap: 12 },
  skeleton: { borderRadius: 16, backgroundColor: colors.line, height: 100 },
  field: { minHeight: 48, backgroundColor: colors.panel, borderColor: colors.line, borderWidth: 1, borderRadius: 12, color: colors.ink, padding: 12, fontSize: 15 },
  error: { color: colors.dangerText, fontSize: 14 },
}));
