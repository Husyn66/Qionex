import { BottomNav } from '@/components/BottomNav';
import { ErrorState } from '@/components/ui';
import { DetailSkeleton } from '@/components/Skeleton';
import { useMe } from '@/hooks/queries';
import { ApiError } from '@/lib/api';
import { useNav, type Screen } from '@/lib/nav';
import { AdminScreen } from '@/screens/Admin';
import { BoardScreen } from '@/screens/Board';
import { ListingDetailScreen } from '@/screens/ListingDetail';
import { ListingFormScreen } from '@/screens/ListingForm';
import { ProfileScreen } from '@/screens/Profile';
import { RulesGate } from '@/screens/RulesGate';
import { ServiceDetailScreen } from '@/screens/ServiceDetail';
import { ServiceFormScreen } from '@/screens/ServiceForm';
import { ServicesScreen } from '@/screens/Services';
import { SettingsScreen } from '@/screens/Settings';
import { TripDetailScreen } from '@/screens/TripDetail';
import { TripFormScreen } from '@/screens/TripForm';
import { TripsScreen } from '@/screens/Trips';

function renderScreen(screen: Screen) {
  switch (screen.name) {
    case 'service': return <ServiceDetailScreen key={`s${screen.id}`} id={screen.id} />;
    case 'listing': return <ListingDetailScreen key={`l${screen.id}`} id={screen.id} />;
    case 'trip': return <TripDetailScreen key={`t${screen.id}`} id={screen.id} />;
    case 'service-form': return <ServiceFormScreen id={screen.id} />;
    case 'listing-form': return <ListingFormScreen id={screen.id} group={screen.group} />;
    case 'trip-form': return <TripFormScreen />;
    case 'settings': return <SettingsScreen />;
    case 'admin': return <AdminScreen />;
  }
}

export function App() {
  const { data: me, isLoading, error, refetch } = useMe();
  const { tab, stack } = useNav();

  if (isLoading) return <DetailSkeleton />;
  if (error) {
    const blocked = error instanceof ApiError && error.status === 403;
    const unauth = error instanceof ApiError && error.status === 401;
    return (
      <ErrorState
        error={new Error(blocked ? 'Ваш аккаунт заблокирован в сообществе.' : unauth ? 'Откройте приложение из Telegram-бота сообщества.' : error.message)}
        onRetry={blocked || unauth ? undefined : () => refetch()}
      />
    );
  }
  if (me && !me.rules_accepted_at) return <RulesGate />;

  const top = stack[stack.length - 1];
  return (
    <div className="mx-auto min-h-screen max-w-xl">
      {top ? renderScreen(top) : (
        <>
          {tab === 'services' && <ServicesScreen />}
          {tab === 'board' && <BoardScreen />}
          {tab === 'trips' && <TripsScreen />}
          {tab === 'profile' && <ProfileScreen />}
        </>
      )}
      <BottomNav />
    </div>
  );
}
