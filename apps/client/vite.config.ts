import path from 'node:path'
import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// https://vite.dev/config/
export default defineConfig({
	// Relative paths, so the built pages work at any address, such as /snapicat/
	base: './',
	plugins: [react(), tailwindcss()],
	resolve: {
		alias: {
			'@': path.resolve(__dirname, './src'),
		},
	},
	server: {
		port: 5174,
		// For `yarn dev`: send API requests to the snAPIcat server started with ./run-demo.sh
		proxy: {
			'/api': 'http://127.0.0.1:8080',
		},
	},
})
