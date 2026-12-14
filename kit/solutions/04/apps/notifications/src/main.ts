import { NestFactory } from '@nestjs/core';
import { type MicroserviceOptions, Transport } from '@nestjs/microservices';
import { KAFKA } from '@hopla/contracts';
import { NotificationsModule } from './notifications.module.js';

const app = await NestFactory.createMicroservice<MicroserviceOptions>(NotificationsModule, {
  transport: Transport.KAFKA,
  options: {
    client: { clientId: 'notifications', brokers: [...KAFKA.brokers] },
    consumer: { groupId: 'notifications' },
    postfixId: '',
  },
});
app.enableShutdownHooks(); // à l'arrêt (Ctrl+C), quitter le groupe tout de suite
await app.listen();
