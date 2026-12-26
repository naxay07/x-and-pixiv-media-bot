Telegram bot that saves images videos on twitter links you’ve sent in full resolution. You might refer to  
- image max url’s source code  
- pixiv downloader’s source code  
- TwitterX Media Downloader.user.js userscript’s code  
- Other bots source codes  
Though you’re not limited by these, you can do research and do accordingly  
I’ll send telegram bot only link. It can save image/video to,  
- Nextcloud  
- Send back to telegram chat  
- A local folder  
It can be any of those combinations at the same time too. It can be a combination of images/videos. e.g. images just saved to nextcloud but if it’s a video send it back to telegram chat.  
Also there should be a setting for sending them as compressed/quick or file if telegram chats chosen.  
Tags functionality: if a certain message is sent with the link save it to a certain folder. E.g. if ‘fatih terim’ is sent alongside the link, save it to fatih terim folder in nextcloud not the usual place. Also tags should accommodate for common spelling mistakes, and tags initials should work too.  
File naming scheme: @{user-id}-{status-id}  
ENVIRONMENT:  
I want to deploy this to a server so docker/podman environment would be best. This computer has podman environment so you can use it for testing though server has docker environment. If you work over a suitable image already available that would be best for space and resources (e.g. working over an alpine container or official python container etc. etc.)  
LANGUAGE:  
You can choose freely.  
FOR CHANGING SETTINGS UI:  
- Telegram now has apps functionality, bots can open pages for things like this  
- Maybe a webui?  
- Environment variables-docker/podman environment  
FUTURE PLANS:  
Pixiv functionality. There are libraries available that can already achieve that.  
   
There are similar bots available too. I’ve added one of them’s source code. Saving to multiple places info and tags are what is important to me  
