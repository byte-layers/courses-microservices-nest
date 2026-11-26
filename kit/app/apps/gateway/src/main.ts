import { Logger } from '@nestjs/common';
import { NestFactory } from '@nestjs/core';
import { PORTS } from '@hopla/contracts';
import { GatewayModule } from './gateway.module.js';

const host = process.env.GATEWAY_HOST ?? '127.0.0.1';
const port = Number(process.env.GATEWAY_PORT ?? PORTS.gateway);

// La gateway, elle, est une application HTTP classique : c'est la porte des clients.
const app = await NestFactory.create(GatewayModule);
await app.listen(port, host);
new Logger('gateway').log(`Gateway HTTP sur http://${host}:${port}`);
