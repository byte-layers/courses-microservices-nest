import { Logger } from '@nestjs/common';
import { NestFactory } from '@nestjs/core';
import { type MicroserviceOptions, Transport } from '@nestjs/microservices';
import { PORTS } from '@hopla/contracts';
import { RidesModule } from './rides.module.js';

const host = process.env.RIDES_HOST ?? '127.0.0.1';
const port = Number(process.env.RIDES_PORT ?? PORTS.rides);

const app = await NestFactory.createMicroservice<MicroserviceOptions>(RidesModule, {
  transport: Transport.TCP,
  options: { host, port },
});
await app.listen();
new Logger('rides').log(`Service rides à l'écoute en TCP sur ${host}:${port}`);
