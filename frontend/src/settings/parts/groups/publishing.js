// The settings under "Public booru"; settingsIndex.js explains the fields.

// One booru's settings. There are two of them, your own and the server library's, with
// the same rows; `prefix` keeps their ids apart.
function booruSettings(prefix, whose) {
  return [
    {
      id: `${prefix}-enabled`,
      title: 'Open to everyone',
      description: `Anyone with the address can look at the posts you choose below and download them, without an account. Nothing else of ${whose} is shown.`,
      words: 'publish public share internet online on off website gallery visitors strangers',
    },
    {
      id: `${prefix}-name`,
      title: 'Address',
      description: 'The last part of the address. 3 to 40 small letters, numbers and dashes.',
      words: 'url link name website',
    },
    {
      id: `${prefix}-texts`,
      title: 'What visitors read',
      description: 'A title, a few words about it, and how to reach you: a web or mail address.',
      more: 'Visitors write to the contact about a picture that should not be there. Everybody can read it, so do not use an address you want to keep to yourself.',
      words: 'title description about contact mail email report',
    },
    {
      id: `${prefix}-ratings`,
      title: 'Ratings to show',
      description: 'Only posts with a ticked rating are shown.',
      words: 'safe sketchy unsafe nsfw adult explicit',
    },
    {
      id: `${prefix}-tags`,
      title: 'Which of these posts',
      description: 'Choose the posts by tag, so that nothing gets out because it was forgotten.',
      more: 'A tag used only for this, such as “public”, is the safest: a post is shown from the moment it has the tag. Separate tags with a space and write them as they are stored, for example blue_hair.',
      words: 'everything all required excluded hide filter choose which posts',
    },
    {
      id: `${prefix}-metadata`,
      title: 'Leave hidden details in the files',
      description: 'Off, what a camera or program wrote into a file is taken out before a visitor gets it. A phone photo often holds the place it was taken.',
      words: 'exif metadata gps location place camera privacy',
    },
    {
      id: `${prefix}-sources`,
      title: 'Show where posts came from',
      description: 'Visitors see the source link of each post.',
      words: 'source link artist credit origin',
    },
    {
      id: `${prefix}-search-engines`,
      title: 'Let search engines find it',
      description: 'Off, Google and others are asked to stay away. Not all of them listen.',
      words: 'google bing index robots seo find',
    },
    {
      id: `${prefix}-preview`,
      title: 'What visitors will see',
      description: 'Exactly these posts, with exactly what is told about them. Open one to see it.',
      words: 'preview check count posts look',
    },
  ]
}

export const publishing = {
  id: 'publishing',
  title: 'Public booru',
  hint: 'Show posts to anyone, without an account',
  sections: [
    {
      id: 'publishing',
      title: 'Publishing on this server',
      scope: 'server',
      saves: 'now',
      adminOnly: true,
      settings: [
        {
          id: 'publishing-allowed',
          title: 'Accounts may publish posts',
          description: 'Each account can then open part of its own library to everyone. Nothing becomes public by turning this on. Turning it off closes every public booru here at once.',
          words: 'public booru allow permission share internet everybody',
        },
      ],
    },
    {
      id: 'my-booru',
      title: 'My public booru',
      scope: 'account',
      saves: 'button',
      publishing: true,
      settings: booruSettings('booru', 'your library'),
    },
    {
      id: 'server-booru',
      title: 'Public booru of the server library',
      scope: 'server',
      saves: 'button',
      adminOnly: true,
      collapsed: true,
      settings: booruSettings('server-booru', 'the server library'),
    },
  ],
}
