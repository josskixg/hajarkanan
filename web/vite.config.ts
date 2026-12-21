import { sveltekit } from '@sveltejs/kit/vite';
import tailwindcss from '@tailwindcss/vite';
import { defineConfig } from 'vite';

const webPort = Number(process.env.WEB_PORT || process.env.PORT || 5173);

export default defineConfig({
	plugins: [tailwindcss(), sveltekit()],
	server: {
		port: Number.isFinite(webPort) && webPort > 0 && webPort <= 65535 ? webPort : 5173,
		strictPort: false
	}
});
