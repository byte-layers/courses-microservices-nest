import { Body, Controller, Get, Inject, Param, Post } from '@nestjs/common';
import type { ClientProxy } from '@nestjs/microservices';
import type { Observable } from 'rxjs';
import { RIDES, type Ride, type RideRequest } from '@hopla/contracts';
import { toHttpError } from './to-http-error.js';

@Controller('rides')
export class RidesController {
  constructor(@Inject('RIDES_CLIENT') private readonly rides: ClientProxy) {}

  @Post()
  request(@Body() body: RideRequest): Observable<Ride> {
    return this.rides.send<Ride, RideRequest>(RIDES.request, body).pipe(toHttpError());
  }

  @Get(':id')
  findOne(@Param('id') id: string): Observable<Ride> {
    return this.rides.send<Ride, string>(RIDES.findOne, id).pipe(toHttpError());
  }

  @Post(':id/complete')
  complete(@Param('id') id: string): Observable<Ride> {
    return this.rides.send<Ride, string>(RIDES.complete, id).pipe(toHttpError());
  }
}
