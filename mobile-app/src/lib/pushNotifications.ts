export async function registerPushDevice(_accessToken: string): Promise<boolean> {
  return false;
}

export async function unregisterPushDevice(_accessToken: string): Promise<void> {
  return Promise.resolve();
}

export async function clearPushDeviceToken(): Promise<void> {
  return Promise.resolve();
}

export function usePushNotificationObserver(_onNotification?: () => void): void {
  void _onNotification;
}
