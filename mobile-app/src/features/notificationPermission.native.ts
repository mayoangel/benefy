
import type { NotificationPermission } from './notificationPermission.types';
import { Platform } from 'react-native';

export async function notificationPermission(
  request = false
): Promise<NotificationPermission> {
  const Notifications = await import('expo-notifications');

  // Consultar permisos actuales
  let result = await Notifications.getPermissionsAsync();

  // Solicitar permisos cuando el usuario lo indique
  if (request) {
    result = await Notifications.requestPermissionsAsync();
  }

  const allowed =
    result.granted ||
    result.ios?.status ===
      Notifications.IosAuthorizationStatus.PROVISIONAL;

  if (!allowed) {
    return result.status === 'denied' || !result.canAskAgain
      ? 'denied'
      : 'undetermined';
  }

  // Configurar canal Android después de comprobar los permisos
  if (Platform.OS === 'android') {
    await Notifications.setNotificationChannelAsync(
      'benefy-push',
      {
        name: 'Benefy',
        importance: Notifications.AndroidImportance.HIGH,
      }
    );
  }

  return 'granted';
}
