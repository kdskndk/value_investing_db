import type { NextConfig } from 'next'

const nextConfig: NextConfig = {
  // Results are private: never let a CDN or browser cache keep a copy.
  async headers() {
    return [{ source: '/:path*', headers: [{ key: 'Cache-Control', value: 'private, no-store' }, { key: 'X-Robots-Tag', value: 'noindex' }] }]
  },
}

export default nextConfig
