# Support Agent

**[Try the live demo](https://support-agent-blue-psi.vercel.app)**

A customer support agent for a made-up online shop. It looks up orders and policies itself, and **asks staff before any
refund or cancellation**. Every customer, order and policy here is invented.

1. The customer writes a message.
2. The AI chooses tools: list orders, look up an order, search policies, ask for a refund or cancellation, or call a person.
3. Code runs the tool, checks the shop's rules and sends the result back, until the AI has an answer.
4. Staff see every step and approve or decline each request.

## Why the AI can't be talked into a refund

- It has no refund tool. It can only create a request, and one staff-only endpoint does the refund.
- Code checks the refund window, final sale and delivery status, and works out the amount. The AI can't set it.
- The customer comes from the chat, not the AI, so one customer's chat can't open another's orders.
- Each item can be requested once, and each request decided once.
- After 6 AI requests without an answer, the chat goes to a person.
- Every reply is checked against the real tool results. A reply that mentions an unknown amount, an approval that didn't
  happen or a link is blocked (`guard.py`). It catches common wording in English, not every possible phrase.
- Staff see the customer's own words next to each request, not the AI's version.
- The staff desk needs the password set as `STAFF_PASSWORD` in `backend/.env`, and stays locked without one. Ten wrong
  passwords block sign-in for 15 minutes.
- The demo login needs no password, but only reaches chats started in the same browser. `DEMO_LOGIN=false` turns it off.
- Each visitor gets 10 messages a day, counted by browser and by internet connection, so clearing cookies doesn't help much.
  Everyone together gets 90 AI requests a day. Staff with the password have no personal cap. Change these in `config.py`.
- Messages and chats are also limited per hour. On your own computer, the app only answers on that computer's address.

## Run it

You need [uv](https://docs.astral.sh/uv/) and Node.js 20.9 or newer. Use two terminals.

```
cd backend
uv run uvicorn app.main:app --port 8010
```

```
cd frontend
npm install
npm run dev
```

Open http://localhost:3010. The customer's chat is on the left and the staff desk is on the right. Each browser gets its
own copy of the orders, so visitors don't affect each other. To start again, use a private window. To erase everything, stop
the backend and delete `backend/shop.sqlite`.

**Practice mode** is used when there is no key. Replies follow fixed rules in `models.py`, so it is not AI.

**Real AI:** copy `backend/.env.example` to `backend/.env`, paste one key and restart the backend. It works with Groq,
Grok (xAI) or Google Gemini. One customer message can take several requests, and messages are sent to that company.

## Put it online

`vercel.json` runs the screens and the API as one Vercel project.

1. Import the repository in Vercel.
2. In the project's Storage tab, add a free Turso database. It sets `TURSO_DATABASE_URL` and `TURSO_AUTH_TOKEN`.
3. Add `GROQ_API_KEY` and `STAFF_PASSWORD` as environment variables, then redeploy.

## Check it

```
cd backend
uv run pytest
```

The tests use stand-ins for the AI. They check the rules and the safety limits, not how well a real AI answers.

## Not done yet

- Testing with a real AI, and a scored set of test chats
- Sign-in for customers. In this demo anyone can pick a made-up customer
