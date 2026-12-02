import { useMutation } from '@tanstack/react-query'
import { useApi } from '../api'

interface GenerateXMLRequest {
	books: string[]
	format: 'marcxml' | 'marc'
}

interface GenerateXMLResponse {
	success: boolean
	content_base64: string
	missing: string[]
}

export const useGenerateXML = () => {
	const api = useApi()

	return useMutation<GenerateXMLResponse, Error, GenerateXMLRequest>({
		mutationFn: async (data) => {
			const response = await api.post<GenerateXMLResponse>(`/generate_xml`, data)
			return response.data
		},
	})
}
