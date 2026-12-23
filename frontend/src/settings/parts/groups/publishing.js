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
      description: 'Off, what a camera or program wrote into a file is taken out before a visitor gets it, and so are the subtitles of a video. A phone photo often holds the place it was taken.',
      words: 'exif metadata gps location place camera privacy subtitles',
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
      id: `${prefix}-listed`,
      title: 'Let people find it',
      description: 'It is named among the boorus of this server, for whoever asks the server. Off, only who has the address finds it.',
      words: 'list listed directory discover find browse',
    },
    {
      id: `${prefix}-show-added`,
      title: 'Show which boorus I added',
      description: 'Who has added this booru finds the public ones among your own boorus under “Find more”. Private ones are never told.',
      words: 'neighbours recommend added boorus show list',
    },
    {
      id: `${prefix}-preview`,
      title: 'What visitors will see',
      description: 'Exactly these posts, with exactly what is told about them. Open one to see it.',
      words: 'preview check count posts look',
    },
    {
      id: `${prefix}-apply`,
      frozen: true,
      title: 'Ask to be on another server’s list',
      description: 'Its admin looks at your booru and decides. Everyone on that server then finds it.',
      words: 'apply application directory list other server recommend',
    },
  ]
}

function inviteSettings(library, whose) {
  return [
    {
      id: `${library}-invite-new`,
      title: 'Invite somebody',
      description: `A link lets one person on another NekoBooru look at all of ${whose}, private posts included, and import from it. They cannot change anything.`,
      more: 'Send the link to that person only: whoever opens it first has it. For showing only some posts, open a public booru and give out its address.',
      words: 'invite link friend share private whole library other server grant access',
    },
    {
      id: `${library}-invite-list`,
      title: 'Who is invited',
      description: 'Taking an invite back works at once.',
      words: 'revoke take back remove last used access friends',
    },
  ]
}

export const publishing = {
  id: 'publishing',
  title: 'Public booru',
  hint: 'Show posts to anyone, invite somebody',
  sections: [
    {
      id: 'publishing',
      hosting: true,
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
        {
          id: 'invites-allowed',
          title: 'Accounts may invite people on other servers',
          description: 'An invite lets one person on another NekoBooru look at a whole library, without an account here. Only admins can invite to the server library. Turning this off stops every invite until it is on again.',
          words: 'invite private share friend link other server grant allow',
        },
        {
          id: 'server-moved',
          frozen: true,
          title: 'This server has a new address',
          description: 'Tell other servers where it was before, so that boorus from here stay on their lists and with the people who added them.',
          more: 'Open this page at the new address first. The lists your boorus asked to be on are told at once. People who added a booru or were invited are taken along the next time their server asks, as long as the old address still leads here: keep it for a while. Whoever comes too late adds the booru again.',
          words: 'moved move domain address changed new old url host rename',
        },
      ],
    },
    {
      id: 'my-booru',
      hosting: true,
      title: 'My public booru',
      scope: 'account',
      saves: 'button',
      publishing: true,
      settings: booruSettings('booru', 'your library'),
    },
    {
      id: 'mine-invites',
      hosting: true,
      title: 'Invites to my library',
      scope: 'account',
      saves: 'now',
      inviting: true,
      settings: inviteSettings('mine', 'your library'),
    },
    {
      id: 'server-booru',
      hosting: true,
      title: 'Public booru of the server library',
      scope: 'server',
      saves: 'button',
      adminOnly: true,
      collapsed: true,
      settings: booruSettings('server-booru', 'the server library'),
    },
    {
      id: 'server-invites',
      hosting: true,
      title: 'Invites to the server library',
      scope: 'server',
      saves: 'now',
      adminOnly: true,
      inviting: true,
      collapsed: true,
      settings: inviteSettings('server', 'the server library'),
    },
    {
      id: 'booru-list',
      hosting: true,
      title: 'This server’s list of boorus',
      scope: 'server',
      saves: 'now',
      adminOnly: true,
      settings: [
        {
          id: 'booru-list-taking',
          title: 'Let others apply',
          description: 'Owners of public boorus on other servers can ask to be on the list. Nobody gets on it without you.',
          words: 'directory applications taking apply list',
        },
        {
          id: 'booru-list-entries',
          title: 'The list',
          description: 'Every account here finds these boorus under Boorus, “Find more”. The list is public. Look at a booru before you put it on. This server asks once a day whether each is still there.',
          words: 'directory approve refuse remove entries applications recommend key changed closed gone unreachable adult mark title renamed',
        },
      ],
    },
  ],
}
