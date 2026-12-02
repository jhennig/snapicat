import { useEffect, useState } from 'react'
import { useApi } from './api'
import { toSearchCriteria } from './search-criteria'

interface QueryPreview {
	query: string
	error: string
	loading: boolean
}

const API_CODE = import.meta.env.VITE_API_CODE
const codeParam = API_CODE ? `?code=${API_CODE}` : ''

// Shows the query the server would send for one row, using the same code as the search
export const useQueryPreview = (
	row: Record<string, unknown> | undefined,
	customQuery: string,
): QueryPreview => {
	const api = useApi()
	const [preview, setPreview] = useState<QueryPreview>({ query: '', error: '', loading: false })
	const rowKey = row ? JSON.stringify(toSearchCriteria(row)) : ''

	// biome-ignore lint/correctness/useExhaustiveDependencies: rowKey represents row
	useEffect(() => {
		if (!row) {
			setPreview({ query: '', error: '', loading: false })
			return
		}
		const controller = new AbortController()
		setPreview((current) => ({ ...current, loading: true }))
		const timer = setTimeout(async () => {
			try {
				const response = await api.post<{ query: string; error: string }>(
					`/preview_query${codeParam}`,
					{ appendSearchQuery: customQuery, row: JSON.parse(rowKey) },
					{ signal: controller.signal },
				)
				setPreview({ query: response.data.query, error: response.data.error, loading: false })
			} catch {
				if (!controller.signal.aborted) {
					setPreview({ query: '', error: "Couldn't load the preview", loading: false })
				}
			}
		}, 400)
		return () => {
			clearTimeout(timer)
			controller.abort()
		}
	}, [rowKey, customQuery, api])

	return preview
}
