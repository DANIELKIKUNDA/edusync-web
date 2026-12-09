// Interface compilée (frontend/dist) servie pour le robot PDF, avec l'API locale derrière /api et /health.
const app = Number(process.env.ROBOT_APP_PORT || 5380), api = `http://127.0.0.1:${process.env.ROBOT_API_PORT || 58300}`;
export default {preview: {host: '127.0.0.1', port: app, strictPort: true,
  proxy: {'/api': api, '/health-api': {target: api, rewrite: () => '/health'}, '/health': api}}};
