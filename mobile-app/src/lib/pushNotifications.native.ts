import Constants from 'expo-constants';
import {
  AndroidImportance,
  IosAuthorizationStatus,
  addNotificationReceivedListener,
  addNotificationResponseReceivedListener,
  clearLastNotificationResponse,
  getExpoPushTokenAsync,
  getLastNotificationResponse,
  getPermissionsAsync,
  setNotificationChannelAsync,
  setNotificationHandler,
} from 'expo-notifications';
import * as SecureStore from 'expo-secure-store';
import { router } from 'expo-router';
import { useEffect } from 'react';
import { Platform } from 'react-native';

import { eliminarDispositivoPush, registrarDispositivoPush } from './api';

const CHANNEL_ID = 'benefy-push';
const TOKEN_STORAGE_KEY = 'benefy.expo-push-token';

setNotificationHandler({
  handleNotification: async () => ({
    shouldPlaySound: true,
    shouldSetBadge: true,
    shouldShowBanner: true,
    shouldShowList: true,
  }),
});

async function removeStoredPushToken(accessToken: string) {
  const storedToken = await SecureStore.getItemAsync(TOKEN_STORAGE_KEY);
  if (!storedToken) return;
  await eliminarDispositivoPush(storedToken, accessToken);
  await SecureStore.deleteItemAsync(TOKEN_STORAGE_KEY);
}

export async function registerPushDevice(accessToken: string): Promise<boolean> {
  if (Platform.OS === 'android') {
    await setNotificationChannelAsync(CHANNEL_ID, {
      name: 'Benefy',
      importance: AndroidImportance.HIGH,
      vibrationPattern: [0, 250, 250, 250],
    });
  }

  const permission = await getPermissionsAsync();
  const granted = permission.granted
    || permission.ios?.status === IosAuthorizationStatus.PROVISIONAL;
  if (!granted) {
    await removeStoredPushToken(accessToken);
    return false;
  }

  const projectId = Constants.expoConfig?.extra?.eas?.projectId
    ?? Constants.easConfig?.projectId;
  if (!projectId) {
    throw new Error('Falta vincular la app con un proyecto EAS para registrar notificaciones push.');
  }

  const expoPushToken = (await getExpoPushTokenAsync({ projectId })).data;
  const previousToken = await SecureStore.getItemAsync(TOKEN_STORAGE_KEY);
  if (previousToken && previousToken !== expoPushToken) {
    await eliminarDispositivoPush(previousToken, accessToken);
  }
  await SecureStore.setItemAsync(TOKEN_STORAGE_KEY, expoPushToken);
  await registrarDispositivoPush(expoPushToken, accessToken);
  return true;
}

export async function unregisterPushDevice(accessToken: string): Promise<void> {
  await removeStoredPushToken(accessToken);
}

export async function clearPushDeviceToken(): Promise<void> {
  await SecureStore.deleteItemAsync(TOKEN_STORAGE_KEY);
}

export function usePushNotificationObserver(onNotification?: () => void): void {
  useEffect(() => {
    const showNotifications = () => {
      onNotification?.();
    };
    const received = addNotificationReceivedListener(showNotifications);
    const response = addNotificationResponseReceivedListener(() => {
      showNotifications();
      router.navigate('/(tabs)/(home)/notifications');
    });
    const lastResponse = getLastNotificationResponse();
    if (lastResponse) {
      showNotifications();
      router.navigate('/(tabs)/(home)/notifications');
      clearLastNotificationResponse();
    }

    return () => {
      received.remove();
      response.remove();
    };
  }, [onNotification]);
}
