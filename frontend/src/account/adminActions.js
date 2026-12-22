// The admin log in words: what each action the server records means. `about` is
// what it was done to, mostly the name of an account.
const WORDS = {
  account_created: (about) => `added the account ${about}`,
  account_activated: (about) => `let ${about} sign in again`,
  account_deactivated: (about) => `deactivated ${about}`,
  admin_added: (about) => `made ${about} an admin`,
  admin_removed: (about) => `took admin rights from ${about}`,
  password_set: (about) => `set a new password for ${about}`,
}

// An action this page does not know yet is shown as the server calls it.
export function actionInWords({ action, about }) {
  const words = Object.hasOwn(WORDS, action) && WORDS[action]
  return words ? words(about) : [action, about].filter(Boolean).join(': ')
}
