import { Stack } from 'expo-router';

export const unstable_settings = { anchor: 'register' };

export default function Layout() {
  return <Stack screenOptions={{ headerShown: false }} />;
}
