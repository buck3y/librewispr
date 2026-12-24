# The same LibreWispr on all your devices

LibreWispr can keep your words, snippets and styles the same on every device you use, and your history too if you want. Dictate on one, and pick up on the other.

It goes through a server that you run yourself, for example on a Raspberry Pi. [Your own server](self-hosting.md) shows how, in about five minutes. Without a server, nothing changes: LibreWispr works as it always did.

**Sync is new, and nobody outside the project has audited it yet.** The design is [written down](sync-protocol.md), so that anyone can check it.

## What syncs

| | |
| --- | --- |
| Your dictionary, and what LibreWispr has learned | Always |
| Snippets | Always |
| Formal or casual, and your own wishes for each kind of app and for notes | Always |
| History | Only if you switch it on |
| Recordings: text, notes and who said what | Only if you switch it on |
| Sound, and pictures of slides | Never. They stay where they were recorded |
| API keys, server addresses for models, the microphone, the dictation key and other settings | Never |

History and recordings have a switch on each device. A dictation goes from one device to another only if both have it on.

## Who can read it

Your devices lock everything before they send it, and only your devices have the key. The server can't open it, and neither can someone who steals the server or its backups.

The server does see that you have an account, how many devices you have, when they sync and from which address, how many things you've stored and roughly how big they are. [The full list](sync-protocol.md#what-each-party-can-and-cant-get)

It doesn't protect a device itself. Someone who can use your unlocked computer can read what's in LibreWispr, as before.

## Set it up

You need a server and an invitation from it. On your own server, [this command](self-hosting.md#3-make-an-invitation) makes one. If someone else runs the server, ask them.

1. Open **Settings**, find **Devices** and choose **Set up**. Paste the invitation.
2. LibreWispr shows 12 words. **Write them down on paper** and keep them somewhere safe. If you ever lose all your devices, they're the only way back. Nobody can reset them, and whoever has them can read everything.
3. That's it. LibreWispr now syncs by itself, a few seconds after something changes, and looks for news every minute.

## Add another device

1. On the device that already syncs, choose **Connect another device**. It shows a QR code and a link.
2. On the new one, choose **Join my other devices** and paste the link. If you can't copy the link, choose **Type a code instead** and type in what you see. The QR code is for phones, and there's no LibreWispr for phones yet.
3. Both devices now show a number. If it's the same, say so on both. If it isn't, choose **No**: someone may be in between.

What was already on the new device stays, and is added to the rest.

## Pick up where you left off

With history switched on, your last dictations from other devices are in the list, marked with the device's name. You can search, copy and correct them like your own.

It also works for a project. Say you talked to a coding agent on your laptop and now sit at your desktop. In the project's folder there, run:

```sh
claude "$(librewispr recap)"
```

You get everything you said in the last session, also when that was on the laptop. LibreWispr recognises the project by the name of its folder, so the folder has to be called the same on both. Files don't sync, so use git for those.

## Good to know

- **Offline** everything works as usual. LibreWispr catches up when it can.
- **Deleting** something deletes it on all devices that sync it. **Delete history** too. The server drops it as well, but backups of the server still have the sealed copy.
- **"Keep for"** counts for what you dictate on that device. After that time it's deleted everywhere. What came from other devices then goes from this device only.
- **Going back to an earlier LibreWispr** for a while is fine. It knows nothing of sync, so what you delete there goes from your other devices only if it was said on this one.
- **If you change the same thing on two devices** while one is offline, nothing is lost quietly. Two different texts for one snippet both stay, one with the device's name behind it. [All the rules](sync-protocol.md#when-two-devices-change-the-same-thing)
- **Deleted here, changed there:** if you changed it by hand, it stays.
- Your word count and streak are for each device.
- A recording syncs up to about 15 hours of talking. A longer one stays on its device, and LibreWispr says so.
- A recording that you marked private stays private on all your devices, so LibreWispr doesn't hand it to agents there either.
- When a device joins, your other devices tell you. If it wasn't you, remove it, and make a new recovery phrase.

## A device is lost or stolen

Do this soon, on any other device:

1. **Settings > Devices**, find it in the list, **Remove**. From then on it gets nothing new, and there's a new key that it doesn't have.
2. Look at the same list on your other devices, to see that it's gone there too.
3. If the 12 words were lost with it, choose **More > New recovery phrase**.

What was already on the device is still on it. LibreWispr can't delete that from a distance. A screen lock and disk encryption are what protect it.

**All your devices are gone?** Install LibreWispr on a new one, choose **Use the recovery phrase**, and enter your server's address and the 12 words. Then remove the lost devices.

## Stop

**Settings > Devices > More > Stop on this device.** What's on the device stays. To delete everything from the server too, choose **Delete everything on the server**. Your other devices then stop syncing and keep what they have.

## In the terminal

`librewispr sync` shows how things stand. Everything above works there too:

```sh
librewispr sync setup 'sotto:setup?server=…&invite=…'   # the link from your server
librewispr sync connect                                 # shows a QR code and a link for the other device
librewispr sync join 'sotto:join?server=…'              # on the other device
librewispr sync history on
librewispr sync remove Phone
```

`librewispr sync help` lists the rest.

## If something is wrong

| LibreWispr says | What it means |
| --- | --- |
| Can't reach the server | It's off, or this device has no internet. LibreWispr keeps trying |
| The server doesn't know this device | The server was probably restored from an old backup. Open LibreWispr on a device that has synced for longer, then try again. If that doesn't help, choose **Stop on this device** and join again |
| This device was removed | Someone removed it on another device. If that was a mistake, choose **Stop on this device** and join again |
| The server went back to an older state | Normal after restoring a backup: your devices put back what's missing. If nobody restored one, ask whoever runs the server |
| … damaged, or not from your devices | Something on the server was changed by something else than your devices. It was ignored. If it keeps happening, check the server's disk |
| The server left something out, or shows your devices different things | A fault, or a server you shouldn't trust. Nothing on your devices is lost |
| … different lists of devices | Sync has stopped for safety. Don't go on until you know why |
| … that you had taken away changed your list of devices | An old backup of the server let a removed device or an old phrase back in, and it was used. If you don't know by whom, count it as stolen. Stop sync on all your devices and set it up again |
| There's no recovery phrase any more | The phrase was changed after the backup was made. Choose **More > New recovery phrase** |
| Keep both recovery phrases | The connection broke just as the phrase was being changed. LibreWispr tells you which of the two works as soon as it reaches the server again |
