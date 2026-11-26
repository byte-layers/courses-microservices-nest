import { NestFactory } from '@nestjs/core';
import { PORTS } from '@hopla/contracts';
import { AppModule } from './app.module.js';

const app = await NestFactory.create(AppModule);
await app.listen(Number(process.env.GATEWAY_PORT ?? PORTS.gateway), process.env.GATEWAY_HOST ?? '127.0.0.1');
