import { defineConfig, loadEnv } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

export default defineConfig(({ mode }) => {
  // 加载环境变量，mode 在 dev 时是 'development'，build 时是 'production'
  // 这里主要是为了确保 env 文件被加载，虽然下面直接用了硬编码，但这是好习惯
  const env = loadEnv(mode, process.cwd(), "");

  return {
    plugins: [react(), tailwindcss()],
    
    // 开发服务器特定配置 (仅在 npm run dev 时生效)
    server: {
      port: 5173,
      proxy: {
        // 开发环境：将 /api 转发到 38000
        "/api": {
          target: "http://localhost:38000",
          changeOrigin: true, // 建议开启，解决跨域
        },
      },
    },
  };
});
