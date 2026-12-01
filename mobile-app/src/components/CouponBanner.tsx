import { useState } from 'react';
import { Image, StyleSheet } from 'react-native';

export function CouponBanner({ url }: { url?: string | null }) {
  const [failedUrl, setFailedUrl] = useState<string | null>(null);
  if (!url || url === failedUrl) return null;

  return <Image
    source={{ uri: url }}
    style={styles.banner}
    resizeMode="cover"
    accessible={false}
    onError={() => setFailedUrl(url)}
  />;
}

const styles = StyleSheet.create({
  banner: { width: '100%', height: 144, borderRadius: 16 },
});
