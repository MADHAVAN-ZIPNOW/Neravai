# Single node image reused by every stage to keep Docker disk use small.
FROM node:20-alpine AS deps
WORKDIR /app
COPY package.json package-lock.json* ./
RUN npm install

# Dev: runs standalone; to live-edit, bind-mount only ./src (node_modules stays from the image).
FROM deps AS dev
COPY . .
EXPOSE 5173
CMD ["npm", "run", "dev"]

FROM deps AS build
ARG VITE_API_URL=http://localhost:8000
ENV VITE_API_URL=$VITE_API_URL
COPY . .
RUN npm run build

# Prod: serve the built bundle with vite preview (no extra web-server image).
FROM build AS prod
EXPOSE 5173
CMD ["npm", "run", "preview"]
