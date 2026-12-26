# Connect LinkedIn (only if you want the Post button)

You do not need this. **Copy text** always works. These steps are for you to do; Bellproof cannot do them.

## 1. Make your own LinkedIn app (once)

1. Start Bellproof on the laptop and open **Settings**, then **LinkedIn**. Keep it open: it shows an address you need in step 5.
2. Open [linkedin.com/developers/apps](https://www.linkedin.com/developers/apps) and press **Create app**.
3. Give it a name, for example "My post checker". LinkedIn asks for a Page. If you have none, pick the default Page for individual developers ([help](https://www.linkedin.com/help/linkedin/answer/a548360)). The link to a Page cannot be changed later.
4. Open the **Products** tab. Add both:
   - **Share on LinkedIn**
   - **Sign In with LinkedIn using OpenID Connect**
5. Open the **Auth** tab. Under redirect URLs, add the address Bellproof shows. Normally it is:

   `http://localhost:8750/linkedin/callback`

6. On the same tab you see the **Client ID** and **Client Secret**.

## 2. Connect (about every 60 days)

1. Paste the Client ID and Client Secret into Bellproof's **LinkedIn** page and press **Save keys**. Do not send them to anyone, and never put them in a file.
2. Press **Connect LinkedIn**. LinkedIn's own page opens. Sign in there and press **Allow**.
3. You come back to Bellproof, and it shows your name.

## 3. First post

Bellproof was only tested with a pretend LinkedIn. So for the first one:

1. Approve a short, harmless post and press **Post to LinkedIn**.
2. Pick **Post for connections only**.
3. Look at it on LinkedIn. Check that brackets, `#` and other signs look right. Delete it there if you like.

## What happens with your post

- It goes out only after you approve it **and** press Post. One press, one try. No timer, no automatic retry.
- If LinkedIn clearly says no, nothing was posted and you can press again.
- If LinkedIn gives no clear answer, Bellproof stops and asks you to look. It never posts "again to be sure".
- The same words cannot be posted twice.
- The part that talks to the AI has no way to post.

## Where the keys are

In Windows Credential Manager on this laptop (search Windows for it, then **Windows Credentials**, names starting with `Bellproof/`). **Disconnect** deletes them.

## Not verified yet

Microsoft's pages do not say these clearly, so the first real sign-in and post will show them:

- that a `localhost` address without https is accepted
- that a personal account may use the newer posting address (`/rest/posts`)
