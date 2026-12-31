import { useRoute } from './router';
import { Layout } from './components/Layout';
import { OverviewPage } from './pages/OverviewPage';
import { NewExperimentPage } from './pages/NewExperimentPage';
import { JobsPage } from './pages/JobsPage';
import { ExperimentDetailPage } from './pages/ExperimentDetailPage';

function RouterView() {
  const route = useRoute();
  let page: React.ReactNode = null;
  if (route.name === 'new') page = <NewExperimentPage />;
  else if (route.name === 'jobs') page = <JobsPage initialJobId={route.params.get('job') || undefined} />;
  else if (route.name === 'experiment' && route.expId) page = <ExperimentDetailPage expId={route.expId} params={route.params} />;
  else page = <OverviewPage />;
  return <Layout route={route}>{page}</Layout>;
}

export default RouterView;
