// Envoie un message à un microservice Nest en TCP, sans passer par Nest.
// Usage : node tools/tcp.mjs <port> <nom du message> '<données JSON>'
import { connect } from 'node:net';

const [port, pattern, data = 'null'] = process.argv.slice(2);
const message = JSON.stringify({ pattern, data: JSON.parse(data), id: '1' });
const frame = `${message.length}#${message}`;

const socket = connect(Number(port), '127.0.0.1', () => {
  console.log('envoyé :', frame);
  socket.write(frame);
});
socket.setTimeout(5000, () => {
  console.log('pas de réponse en 5 s');
  socket.destroy();
});
socket.on('data', (chunk) => {
  console.log('reçu   :', chunk.toString());
  socket.end();
});
socket.on('error', (err) => {
  console.log('erreur :', err.code);
  process.exitCode = 1;
});
