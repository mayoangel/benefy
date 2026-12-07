import { useState } from 'react';
import { Image, StyleSheet, View } from 'react-native';

const bannerHeight = 144;

export function CouponBanner({ url }: { url?: string | null }) {
  const [failedUrl, setFailedUrl] = useState<string | null>(null);
  const [loadedSize, setLoadedSize] = useState<{ url: string; width: number }>();
  if (!url || url === failedUrl) return null;

  return <View style={styles.banner}>
    <Image
      source={{ uri: url }}
      style={[styles.image, { width: loadedSize?.url === url ? loadedSize.width : '100%' }]}
      resizeMode="cover"
      accessible={false}
      onLoad={({ nativeEvent }) => {
        const source = nativeEvent.source;
        if (source?.width > 0 && source.height > 0) {
          setLoadedSize({ url, width: bannerHeight * source.width / source.height });
        }
      }}
      onError={() => setFailedUrl(url)}
    />
  </View>;
}

const styles = StyleSheet.create({
  banner: { width: '100%', height: bannerHeight, borderRadius: 16, overflow: 'hidden', alignItems: 'flex-start' },
  image: { minWidth: '100%', height: bannerHeight },
});
