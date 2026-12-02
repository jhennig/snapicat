import { LOGOUT_URL } from '@/config/app'
import { db } from '@/lib/database'
import { REQUEST_HEADERS } from '@/lib/request-headers'
import type { User } from '@/types'
import axios from 'axios'
import { type ReactNode, createContext, useCallback, useContext, useEffect, useState } from 'react'

// The web server signs people in before they reach the app. This only asks the
// server who is signed in, and whether they're allowed to use the app.
interface AuthContextType {
	isAuthenticated: boolean
	user: User | null
	isLoading: boolean
	error: string | null
	demo: boolean
	localTesting: boolean
	canLogOut: boolean
	logout: () => Promise<void>
	retry: () => void
}

const AuthContext = createContext<AuthContextType | undefined>(undefined)

export const AuthProvider = ({ children }: { children: ReactNode }) => {
	const [user, setUser] = useState<User | null>(null)
	const [isLoading, setIsLoading] = useState(true)
	const [error, setError] = useState<string | null>(null)
	const [demo, setDemo] = useState(false)
	const [localTesting, setLocalTesting] = useState(false)
	const [attempt, setAttempt] = useState(0)

	// biome-ignore lint/correctness/useExhaustiveDependencies: attempt reruns the check
	useEffect(() => {
		let cancelled = false
		setIsLoading(true)
		axios
			.get<{ user: string; demo: boolean; localTesting: boolean }>('api/me', {
				headers: REQUEST_HEADERS,
			})
			.then((response) => {
				if (cancelled) {
					return
				}
				setUser({ id: response.data.user, name: response.data.user })
				setDemo(response.data.demo)
				setLocalTesting(response.data.localTesting)
				setError(null)
			})
			.catch((err) => {
				if (cancelled) {
					return
				}
				setUser(null)
				setError(
					err?.response?.data?.error ||
						"Couldn't reach the snAPIcat server. Check your connection and try again.",
				)
			})
			.finally(() => {
				if (!cancelled) {
					setIsLoading(false)
				}
			})
		return () => {
			cancelled = true
		}
	}, [attempt])

	const retry = useCallback(() => setAttempt((n) => n + 1), [])

	const logout = useCallback(async () => {
		// Clear selections from this browser, then sign out of single sign-on
		await db.checked_rows.clear()
		await db.unchecked_rows.clear()
		await db.recent_queried_successful_rows.clear()
		if (LOGOUT_URL) {
			window.location.href = LOGOUT_URL
		}
	}, [])

	return (
		<AuthContext.Provider
			value={{
				isAuthenticated: user !== null,
				user,
				isLoading,
				error,
				demo,
				localTesting,
				canLogOut: Boolean(LOGOUT_URL),
				logout,
				retry,
			}}
		>
			{children}
		</AuthContext.Provider>
	)
}

export const useAuth = (): AuthContextType => {
	const context = useContext(AuthContext)
	if (!context) {
		throw new Error('useAuth must be used within an AuthProvider')
	}
	return context
}
