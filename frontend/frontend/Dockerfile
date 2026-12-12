FROM node:22.15.0-alpine
WORKDIR /app
COPY frontend/package.json ./package.json
RUN npm install
COPY frontend ./
EXPOSE 5173
CMD ["npm", "run", "dev"]
