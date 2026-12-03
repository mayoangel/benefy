import AsyncStorage from '@react-native-async-storage/async-storage';
import { createContext, useContext, useEffect, useState, type ReactNode } from 'react';
import { useColorScheme } from 'react-native';

export const lightColors = {
  navy: '#15385E',
  mint: '#60E6A7',
  green: '#0B7A5C',
  ink: '#191C1E',
  muted: '#626A71',
  background: '#F7F9FB',
  panel: '#FFFFFF',
  subtle: '#F1F5F4',
  line: '#E2E8E6',
  brand: '#15385E',
  onBrand: '#FFFFFF',
  onMint: '#15385E',
  primary: '#15385E',
  onPrimary: '#FFFFFF',
  danger: '#A4212E',
  dangerText: '#A4212E',
  onDanger: '#FFFFFF',
  inactive: '#5B6472',
  positiveSurface: '#E4F9EF',
  backdrop: '#00182D99',
};

export type ThemeColors = typeof lightColors;

const darkColors: ThemeColors = {
  ...lightColors,
  navy: '#E5F1FC',
  green: '#7FEFC2',
  ink: '#EDF3F7',
  muted: '#A9B8C6',
  background: '#0B1420',
  panel: '#132232',
  subtle: '#1C2E40',
  line: '#2C4258',
  brand: '#0F2F4B',
  onBrand: '#F4FAFF',
  onMint: '#0B2237',
  primary: '#60E6A7',
  onPrimary: '#0B2237',
  danger: '#A4212E',
  dangerText: '#FFABB2',
  inactive: '#A6B6C7',
  positiveSurface: '#143B35',
  backdrop: '#050A10BB',
};

export const themePreferences = ['Sistema', 'Claro', 'Oscuro'] as const;
type ThemePreference = typeof themePreferences[number];
const storageKey = 'benefy.theme';

const ThemeContext = createContext<{
  colors: ThemeColors;
  dark: boolean;
  preference: ThemePreference;
  setPreference: (value: ThemePreference) => void;
} | null>(null);

export function BenefyThemeProvider({ children }: { children: ReactNode }) {
  const system = useColorScheme();
  const [storedPreference, setStoredPreference] = useState<ThemePreference | null>(null);
  const [changedPreference, setChangedPreference] = useState<ThemePreference>();
  useEffect(() => {
    let active = true;
    void AsyncStorage.getItem(storageKey).then(
      value => { if (active) setStoredPreference(themePreferences.find(option => option === value) ?? 'Sistema'); },
      () => { if (active) setStoredPreference('Sistema'); },
    );
    return () => { active = false; };
  }, []);

  const preference = changedPreference ?? storedPreference ?? 'Sistema';
  const dark = preference === 'Oscuro' || (preference === 'Sistema' && system === 'dark');
  const setPreference = (value: ThemePreference) => {
    setChangedPreference(value);
    void AsyncStorage.setItem(storageKey, value).catch(() => {});
  };
  return <ThemeContext.Provider value={{ colors: dark ? darkColors : lightColors, dark, preference, setPreference }}>
    {children}
  </ThemeContext.Provider>;
}

export function useBenefyTheme() {
  const theme = useContext(ThemeContext);
  if (!theme) throw new Error('Falta el proveedor de apariencia de Benefy.');
  return theme;
}

export function createThemedStyles<T>(create: (colors: ThemeColors) => T) {
  const light = create(lightColors);
  const dark = create(darkColors);
  return function useThemedStyles() {
    return useBenefyTheme().dark ? dark : light;
  };
}
