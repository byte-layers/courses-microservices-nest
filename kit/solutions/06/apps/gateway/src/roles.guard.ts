import {
  type CanActivate,
  type ExecutionContext,
  ForbiddenException,
  Injectable,
  SetMetadata,
  UnauthorizedException,
} from '@nestjs/common';
import { Reflector } from '@nestjs/core';

// @Roles('passenger') : les rôles qui peuvent appeler cette route.
export const Roles = (...roles: string[]) => SetMetadata('roles', roles);

@Injectable()
export class RolesGuard implements CanActivate {
  constructor(private readonly reflector: Reflector) {}

  canActivate(context: ExecutionContext): boolean {
    const allowed = this.reflector.get<string[]>('roles', context.getHandler());
    if (!allowed) return true;

    // Kong a déjà vérifié la signature et l'expiration du jeton : la gateway ne fait que le lire.
    const header: string = context.switchToHttp().getRequest().headers.authorization ?? '';
    const payload = header.replace(/^Bearer /, '').split('.')[1];
    if (!payload) throw new UnauthorizedException('jeton absent');
    const claims = JSON.parse(Buffer.from(payload, 'base64url').toString('utf8'));

    const roles: string[] = claims.realm_access?.roles ?? [];
    if (!allowed.some((role) => roles.includes(role))) {
      throw new ForbiddenException(`rôle requis : ${allowed.join(' ou ')} ; rôles du jeton : ${roles.join(', ') || 'aucun'}`);
    }
    return true;
  }
}
