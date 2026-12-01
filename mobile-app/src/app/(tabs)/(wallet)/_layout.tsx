import { Stack } from 'expo-router';

export const unstable_settings = { anchor: 'wallet' };

export default function Layout() {
  return <Stack screenOptions={{ headerShown: false }} />;
}
