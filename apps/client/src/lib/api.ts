import { useToast } from '@/hooks/use-toast'
import axios from 'axios'
import React from 'react'
import { REQUEST_HEADERS } from './request-headers'

export interface SearchRequest {
	appendSearchQuery: string
	sortingOrder: string
	books: {
		rowId: number
		[key: string]: any
	}[]
	isRefining?: boolean
}

export interface SearchResponse {
	success: boolean
	books: {
		rowId: number
		[key: string]: any
	}[]
	total_processed?: number
	api_usage_remaining?: number
	// Optional flag used to indicate user-initiated cancellation
	cancelled?: boolean
}

// The API is at "api/" next to the page, so the app works at any address,
// such as https://server.example/snapicat/
const createApiInstance = () => {
	return axios.create({
		baseURL: 'api',
		headers: REQUEST_HEADERS,
		timeout: 2700000, // 45 minutes (2700000ms) to handle long-running search operations
	})
}

const debounce = (func: Function, wait: number) => {
	let timeout: NodeJS.Timeout
	return (...args: any[]) => {
		clearTimeout(timeout)
		timeout = setTimeout(() => func(...args), wait)
	}
}

export const useApi = () => {
	const { toast } = useToast()

	const showErrorToast = React.useMemo(
		() =>
			debounce((title: string, description: string) => {
				toast({
					title,
					description,
					variant: 'destructive',
				})
			}, 1000),
		[toast],
	)

	const api = React.useMemo(() => {
		const instance = createApiInstance()

		instance.interceptors.response.use(
			(response) => response,
			async (error) => {
				if (error.code === 'ECONNABORTED') {
					showErrorToast('Request Timeout', 'The request took too long to complete.')
				}

				if (error.code === 'ERR_NETWORK') {
					showErrorToast('Network Error', 'Please check your internet connection.')
				}

				if (error.response) {
					const { status, data } = error.response

					switch (status) {
						case 400:
							showErrorToast('Error', data.error || 'Invalid request')
							break
						case 401:
							showErrorToast(
								'Signed Out',
								'Your sign-in has expired. Reload the page to sign in again. Your data is saved in this browser.',
							)
							break
						case 403:
							showErrorToast(
								'Access Denied',
								data.error || 'You do not have permission to do this.',
							)
							break
						case 404:
							showErrorToast('Not Found', data.error || 'The requested resource was not found')
							break
						case 500:
							showErrorToast('Server Error', data.message || 'Internal server error occurred.')
							break
						case 503:
							showErrorToast(
								'Not Available',
								data.message || data.error || 'The server is not set up yet.',
							)
							break
						default:
							showErrorToast('Error', 'Something went wrong!')
					}
				}
				return Promise.reject(error)
			},
		)

		return instance
	}, [showErrorToast])

	return api
}

const defaultApi = createApiInstance()
export { defaultApi as api }
