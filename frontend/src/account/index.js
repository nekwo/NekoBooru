// Who is signed in and what they may do. The router opens the sign-in and user screens itself.
// This is the package's door: other packages import from here only.
export { useAuthStore } from './auth.js'
export { signInError } from './signInError.js'
