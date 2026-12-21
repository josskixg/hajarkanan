import { api, ApiError } from './api';
import type { User } from './types';

class AuthState {
	user = $state<User | null>(null);
	loading = $state(false);
	checked = $state(false);
	error = $state<string | null>(null);

	get isAuthenticated(): boolean {
		return this.user !== null;
	}

	get isAdmin(): boolean {
		return this.user?.role === 'admin';
	}

	async refresh(force = false): Promise<User | null> {
		if (this.checked && !force) return this.user;
		this.loading = true;
		this.error = null;
		try {
			const res = await api.authMe();
			this.user = res.user;
		} catch (err) {
			if (err instanceof ApiError && err.status === 401) {
				this.user = null;
			} else {
				this.user = null;
				this.error = err instanceof Error ? err.message : 'Gagal memeriksa sesi.';
			}
		} finally {
			this.loading = false;
			this.checked = true;
		}
		return this.user;
	}

	async login(email: string, password: string): Promise<User> {
		this.loading = true;
		this.error = null;
		try {
			const res = await api.login(email, password);
			this.user = res.user;
			this.checked = true;
			return res.user;
		} catch (err) {
			const msg = err instanceof Error ? err.message : 'Gagal masuk.';
			this.error = msg;
			throw err;
		} finally {
			this.loading = false;
		}
	}

	async register(email: string, password: string, displayName: string): Promise<User> {
		this.loading = true;
		this.error = null;
		try {
			const res = await api.register(email, password, displayName);
			this.user = res.user;
			this.checked = true;
			return res.user;
		} catch (err) {
			const msg = err instanceof Error ? err.message : 'Gagal mendaftar.';
			this.error = msg;
			throw err;
		} finally {
			this.loading = false;
		}
	}

	async logout(): Promise<void> {
		this.loading = true;
		try {
			await api.logout();
		} catch {
			// Clear local session state even if network request fails.
		} finally {
			this.user = null;
			this.checked = true;
			this.loading = false;
		}
	}
}

export const auth = new AuthState();
