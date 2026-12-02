import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader } from '@/components/ui/card'
import { APP_NAME } from '@/config/app'
import { useAuth } from '@/context/authContext'
import { AlertCircle, Loader2, Upload } from 'lucide-react'
import { Navigate } from 'react-router-dom'

// Shown when the server says the person can't use the app, or can't be reached.
// Signing in happens on the campus sign-in page before the app loads.
const Login = () => {
	const { isLoading, isAuthenticated, error, retry } = useAuth()

	if (isAuthenticated) {
		return <Navigate to='/' replace={true} />
	}

	return (
		<div className='min-h-screen flex items-center justify-center bg-gradient-to-br from-blue-50 to-indigo-100 dark:from-gray-900 dark:to-gray-800 px-4'>
			<div className='w-full max-w-md space-y-8'>
				<div className='text-center space-y-4'>
					<div className='flex justify-center'>
						<div className='bg-primary rounded-full p-4'>
							<Upload className='h-8 w-8 text-primary-foreground' />
						</div>
					</div>
					<div className='space-y-2'>
						<h1 className='text-3xl font-bold tracking-tight text-gray-900 dark:text-white'>
							{APP_NAME}
						</h1>
						<h2 className='text-xl font-semibold text-gray-700 dark:text-gray-300'>
							OCLC WorldCat Metadata API Bulk Processing Application
						</h2>
					</div>
				</div>

				<Card className='shadow-lg border-0 backdrop-blur-sm'>
					<CardHeader className='text-center pb-4'>
						<h3 className='text-lg font-semibold text-gray-900 dark:text-white'>
							{isLoading ? 'Checking your sign-in...' : "Can't open snAPIcat"}
						</h3>
					</CardHeader>
					<CardContent className='space-y-6'>
						{!isLoading && error && (
							<div
								role='alert'
								className='flex items-center gap-2 p-3 bg-red-50 dark:bg-red-900/20 border border-red-200 dark:border-red-800 rounded-md'
							>
								<AlertCircle className='h-4 w-4 shrink-0 text-red-500' />
								<p className='text-sm text-red-700 dark:text-red-400'>{error}</p>
							</div>
						)}
						<Button onClick={retry} disabled={isLoading} className='w-full h-12' size='lg'>
							{isLoading ? <Loader2 className='mr-3 h-5 w-5 animate-spin' /> : 'Try again'}
						</Button>
					</CardContent>
				</Card>
			</div>
		</div>
	)
}
export default Login
