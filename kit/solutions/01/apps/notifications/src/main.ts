import { NestFactory } from '@nestjs/core';
import { type MicroserviceOptions, Transport } from '@nestjs/microservices';
import { RABBITMQ } from '@hopla/contracts';
import { NotificationsModule } from './notifications.module.js';

const app = await NestFactory.createMicroservice<MicroserviceOptions>(NotificationsModule, {
  transport: Transport.RMQ,
  options: {
    urls: [process.env.RABBITMQ_URL ?? RABBITMQ.url],
    exchange: RABBITMQ.rideEvents,
    exchangeType: 'fanout',
    queue: RABBITMQ.notificationsQueue,
    noAck: false,
  },
});
await app.listen();
