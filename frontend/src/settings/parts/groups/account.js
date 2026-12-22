// The settings under "Account"; settingsIndex.js explains the fields.
export const account = {
  id: 'account',
  title: 'Account',
  hint: 'Password, sharing, access tokens',
  sections: [
    {
      id: 'sharing',
      title: 'Account and sharing',
      scope: 'account',
      saves: 'button',
      settings: [
        {
          id: 'signed-in',
          title: 'Signed in as',
          description: 'If you forget your password, an admin can set a new one on the Users page.',
          words: 'username login log in profile reset user role admin forgotten',
        },
        {
          id: 'change-password',
          title: 'Change password',
          description: 'This signs you out everywhere else, also in the browser extension and the phone app. You stay signed in here.',
          words: 'new current old secret security sign out log out devices sessions',
        },
        {
          id: 'share-library',
          title: 'Share my library with',
          description: 'Your library is private. Ticked accounts can look at it but not change it.',
          words: 'private public friends people users access permission read-only family',
        },
        {
          id: 'shared-with-me',
          title: 'Shared with me',
          description: 'Libraries that other accounts let you look at.',
          words: 'friends people users access',
        },
      ],
    },
    {
      id: 'api-tokens',
      title: 'Access tokens',
      scope: 'account',
      saves: 'now',
      settings: [
        {
          id: 'api-tokens',
          title: 'API tokens',
          description: 'A token lets the browser extension or a script sign in as you without your password. Revoke one you no longer use.',
          words: 'key secret password login extension connect script generate revoke bearer',
        },
      ],
    },
  ],
}
