// The settings under "Account"; settingsIndex.js explains the fields.
export const account = {
  id: 'account',
  title: 'Account',
  hint: 'Password, sharing, your data',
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
          description: 'Your library is private. Ticked accounts are asked, and can look at it once they accept. They cannot change it.',
          words: 'private public friends people users access permission read-only family',
        },
        {
          id: 'shared-with-me',
          title: 'Shared with me',
          description: 'Libraries that other accounts let you look at. You see one only after you accept it. One you decline is no longer shown to you, and its owner sees that you declined it.',
          words: 'friends people users access offer accept decline refuse hide remove stop unwanted',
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
    {
      id: 'own-data',
      title: 'Your data',
      scope: 'account',
      settings: [
        {
          id: 'storage-used',
          title: 'Space used',
          description: 'What the files you added take on this server, also those in the server library.',
          words: 'storage limit quota full room size gb mb how much',
        },
        {
          id: 'left-over-uploads',
          title: 'Uploads without a post',
          description: 'Files you uploaded but never saved as a post. They take space too, and go by themselves after a week at most.',
          words: 'unfinished abandoned pending waiting temporary files free space delete clear remove',
        },
        {
          id: 'own-deleted-posts',
          title: 'Deleted posts',
          description: 'The files of posts you deleted still take space, until they are removed for good.',
          words: 'trash bin purge erase free space empty remove permanently',
        },
        {
          id: 'export-library',
          title: 'Download my library',
          description: 'One ZIP with your files and their tags, ratings, sources, notes and pools.',
          more: 'What you added to the server library is in it for as long as you may change it. The ZIP is made while it downloads, so a large library takes a while. Keep this page open until it is done.',
          words: 'export backup zip archive save copy take out files move leave',
        },
        {
          id: 'delete-account',
          title: 'Delete my account',
          description: 'Removes your account and your library from this server for good.',
          words: 'remove close leave erase quit goodbye wipe',
        },
      ],
    },
  ],
}
