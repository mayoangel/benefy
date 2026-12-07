import MaterialIcons from '@expo/vector-icons/MaterialIcons';
import { useFocusEffect } from 'expo-router';
import { useCallback, useEffect, useState, type ReactNode } from 'react';
import { Animated, BackHandler, Pressable, ScrollView, StyleSheet, Text, useWindowDimensions, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { createThemedStyles, useBenefyTheme } from '../theme';

export function CouponDetailPanel({ wide, onClose, children, footer, title = 'Detalle del cupón' }: {
  wide: boolean;
  onClose: () => void;
  children: ReactNode;
  footer?: ReactNode;
  title?: string;
}) {
  const styles = useStyles();
  const { colors } = useBenefyTheme();
  const { height } = useWindowDimensions();
  const { top, left, right } = useSafeAreaInsets();
  const [animation] = useState(() => new Animated.Value(0));
  const offset = animation.interpolate({ inputRange: [0, 1], outputRange: [height, 0] });

  useEffect(() => {
    const entrance = Animated.timing(animation, { toValue: 1, duration: 240, useNativeDriver: true });
    entrance.start();
    return () => entrance.stop();
  }, [animation]);

  useFocusEffect(useCallback(() => {
    const subscription = BackHandler.addEventListener('hardwareBackPress', () => {
      onClose();
      return true;
    });
    return () => subscription.remove();
  }, [onClose]));

  return <View style={[StyleSheet.absoluteFill, wide && styles.centered, wide && {
    paddingTop: top + 16, paddingLeft: left + 16, paddingRight: right + 16,
  }]}>
    <Animated.View style={[styles.backdrop, { opacity: animation }]}>
      <Pressable accessibilityRole="button" accessibilityLabel="Cerrar ventana"
        style={StyleSheet.absoluteFill} onPress={onClose} />
    </Animated.View>
    <Animated.View accessibilityViewIsModal onAccessibilityEscape={onClose}
      style={[
        styles.panel,
        wide ? [styles.dialog, { opacity: animation }] : [
          styles.sheet, { paddingRight: right, paddingLeft: left, transform: [{ translateY: offset }] },
        ],
      ]}>
      <View style={styles.header}>
        <Text accessibilityRole="header" style={styles.title}>{title}</Text>
        <Pressable accessibilityRole="button" accessibilityLabel="Cerrar" onPress={onClose} style={styles.close}>
          <MaterialIcons name="close" size={24} color={colors.navy} />
        </Pressable>
      </View>
      <ScrollView style={styles.scroll} contentContainerStyle={styles.body}>
        {children}
      </ScrollView>
      {footer}
    </Animated.View>
  </View>;
}

const useStyles = createThemedStyles(colors => StyleSheet.create({
  backdrop: { ...StyleSheet.absoluteFill, backgroundColor: colors.backdrop },
  centered: { alignItems: 'center', justifyContent: 'center', paddingBottom: 16 },
  panel: { backgroundColor: colors.panel, overflow: 'hidden' },
  dialog: { width: '100%', maxWidth: 560, maxHeight: '90%', flexShrink: 1, borderRadius: 24 },
  sheet: { position: 'absolute', bottom: 0, right: 0, width: '100%', maxHeight: '88%',
    borderTopLeftRadius: 24, borderTopRightRadius: 24 },
  header: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: 8,
    paddingLeft: 16, paddingRight: 8, paddingVertical: 6, borderBottomWidth: StyleSheet.hairlineWidth, borderBottomColor: colors.line },
  title: { flex: 1, color: colors.navy, fontSize: 19, fontWeight: '800' },
  close: { width: 44, height: 44, borderRadius: 22, backgroundColor: colors.subtle,
    alignItems: 'center', justifyContent: 'center' },
  scroll: { flexGrow: 0, flexShrink: 1 },
  body: { padding: 16 },
}));
