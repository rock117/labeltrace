import net from 'node:net'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

const PREFERRED_PORT = Number(process.env.VITE_PORT ?? 5173)

// Windows/Hyper-V 会把一段端口加入保留范围，此时 listen 返回 EACCES。
// 直接顺延到下一个真正可绑定的端口，避免开发服务器起不来。
function canListen(port: number): Promise<boolean> {
  return new Promise((resolve) => {
    const server = net.createServer()
    server.once('error', () => resolve(false))
    server.listen(port, '0.0.0.0', () => server.close(() => resolve(true)))
  })
}

async function pickPort(preferred: number): Promise<number> {
  for (let port = preferred; port < preferred + 1000; port++) {
    if (await canListen(port)) return port
  }
  return preferred
}

export default defineConfig(async () => {
  const port = await pickPort(PREFERRED_PORT)
  return {
    plugins: [react()],
    server: {
      host: true,
      port,
      // 启动瞬间若又被占用，继续向后顺延而不是直接失败
      strictPort: false,
      proxy: {
        '/api': {
          // Compose 开发挂载时用 api:8000；本机默认 8001
          target: process.env.VITE_API_PROXY || 'http://127.0.0.1:8001',
          changeOrigin: true,
        },
      },
    },
  }
})
