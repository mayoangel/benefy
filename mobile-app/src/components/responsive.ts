import { StyleSheet, useWindowDimensions } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

export function useWideLayout() {
  const { width } = useWindowDimensions();
  const { left, right } = useSafeAreaInsets();
  return width - left - right >= 768;
}

export const responsiveStyles = StyleSheet.create({
  authForm: { width: '100%', maxWidth: 520, alignSelf: 'center' },
  centeredAuthForm: { maxWidth: 460 },
  centeredAuthBrand: { justifyContent: 'center', marginBottom: 16 },
  centeredText: { textAlign: 'center' },
  grid: { flexDirection: 'row', flexWrap: 'wrap', gap: 14 },
  gridItem: { width: '48.5%' },
});
