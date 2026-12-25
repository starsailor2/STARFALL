"""No needless tabs or windows: "open <site>" goes to its open tab, a step plan keeps to the tab it opened,
and an app that is already open is switched to, not started again."""
from pathlib import Path
import sys
import unittest
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'desktop')]
from daily_commands import is_home, site_marks
from quick_commands import PlanTabs, site_tab

# The tab strip a live run left ("compare the price of AirPods Pro 3 on Amazon and Flipkart"), as Chrome names them.
STRIP=[
    {'id':'1','name':'Hot Job Opportunities Waiting For You - someone@gmail.com - Gmail'},
    {'id':'2','name':'Online Shopping site in India: Shop Online for Mobiles, Books, Watches, Shoes and More - Amazon.in'},
    {'id':'3','name':'Amazon for AirPods Pro 3 - Google Search','selected':True},
    {'id':'4','name':'Online Shopping Site for Mobiles, Electronics, Furniture, Grocery, Lifestyle, Books & More. Best Offers!'},
    {'id':'5','name':'Flipkart for AirPods Pro 3 - Google Search'},
    {'id':'6','name':'(3) YouTube'},
    {'id':'7','name':'Feed | LinkedIn - Memory usage - 512 MB'},
    {'id':'8','name':'Home / X'},
    {'id':'9','name':'My Drive - Google Drive'},
]


def by_id(found):return found and found['id']


class SiteTabs(unittest.TestCase):
    def test_open_site_finds_its_tab_by_title(self):
        self.assertEqual(by_id(site_tab('Amazon',STRIP)),'2')   # "... - Amazon.in"
        self.assertEqual(by_id(site_tab('Flipkart',STRIP)),'4')  # its home page title never says Flipkart
        self.assertEqual(by_id(site_tab('gmail',STRIP)),'1')
        self.assertEqual(by_id(site_tab('YouTube',STRIP)),'6')   # unread count stripped
        self.assertEqual(by_id(site_tab('LinkedIn',STRIP)),'7')  # Chrome's memory note stripped
        self.assertEqual(by_id(site_tab('X',STRIP)),'8')
        self.assertEqual(by_id(site_tab('Google Drive',STRIP)),'9')

    def test_a_search_that_mentions_the_site_is_not_the_site(self):
        strip=[t for t in STRIP if t['id'] in ('3','5')]
        self.assertIsNone(site_tab('Amazon',strip))
        self.assertIsNone(site_tab('Flipkart',strip))
        self.assertIsNone(site_tab('Amazon',[{'id':'a','name':'Amazon - Google Search'}]))
        self.assertEqual(by_id(site_tab('Google',strip)),'3')  # a Google results page is a Google tab
        self.assertIsNone(site_tab('Google',[{'id':'d','name':'My Drive - Google Drive'}]))

    def test_the_site_name_inside_another_title_does_not_count(self):
        self.assertIsNone(site_tab('Amazon',[{'id':'v','name':'My Amazon haul review - YouTube'}]))
        self.assertIsNone(site_tab('Google',[{'id':'m','name':'someone@gmail.com - Gmail'}]))

    def test_the_current_tab_wins_a_tie(self):
        tabs=[{'id':'a','name':'Trending - YouTube'},{'id':'b','name':'Music - YouTube','selected':True}]
        self.assertEqual(by_id(site_tab('youtube',tabs)),'b')

    def test_only_a_sites_front_page_switches_tabs(self):
        self.assertIsNone(site_tab('LinkedIn notifications',STRIP))  # a page inside the site opens as asked
        self.assertIsNone(site_tab('weather',STRIP))                 # a search, not a site
        self.assertIsNone(site_tab('camera',STRIP))                  # an app, not a site
        self.assertIsNone(site_tab('not a known site',STRIP))
        self.assertTrue(is_home('https://www.amazon.in') and is_home('https://x.com/'))
        self.assertFalse(is_home('https://www.linkedin.com/notifications/') or is_home('https://www.google.com/search?q=weather'))
        self.assertEqual(site_marks('https://www.amazon.in'),('amazon',))
        self.assertEqual(site_marks('https://mail.google.com'),('gmail',))


class PlanKeepsToItsTab(unittest.TestCase):
    """open "Amazon" in a plan opens one new tab; open "Flipkart" and searches in that plan then load there."""
    def setUp(self):
        self.tabs=PlanTabs();self.user=[{'id':'u1','name':'Inbox - Gmail'},{'id':'u2','name':'Docs','selected':True}]

    def test_a_single_request_always_opens_a_new_tab(self):
        self.tabs.begin(None)
        self.assertFalse(self.tabs.opened({'u1','u2'},self.user+[{'id':'n','selected':True}]))
        self.assertEqual(self.tabs.where([{'id':'n','selected':True}]),'new')

    def test_the_users_own_tab_is_never_reused(self):
        self.tabs.begin('plan-1')
        self.assertEqual(self.tabs.where(self.user),'new')
        # the link opened in a tab the user already had (the browser reused it): not the plan's
        self.assertFalse(self.tabs.opened({'u1','u2'},self.user))
        self.assertEqual(self.tabs.where(self.user),'new')

    def test_the_tab_the_plan_opened_is_reused_by_its_next_steps(self):
        self.tabs.begin('plan-1')
        after=[dict(t,selected=False) for t in self.user]+[{'id':'p1','name':'Amazon.in','selected':True}]
        self.assertTrue(self.tabs.opened({'u1','u2'},after))
        self.tabs.begin('plan-1')  # the next step of the same plan
        self.assertEqual(self.tabs.where(after),'here')
        # the user clicked back to their own tab meanwhile: a new tab, their page stays
        self.assertEqual(self.tabs.where([dict(t,selected=t['id']=='u1') for t in after]),'new')

    def test_a_new_plan_owns_nothing(self):
        self.tabs.begin('plan-1')
        self.tabs.opened(set(),[{'id':'p1','selected':True}])
        self.tabs.begin('plan-2')
        self.assertEqual(self.tabs.where([{'id':'p1','selected':True}]),'new')

    def test_a_tab_without_an_id_is_never_the_plans(self):
        self.tabs.begin('plan-1')
        self.assertFalse(self.tabs.opened(set(),[{'name':'Amazon.in','selected':True}]))
        self.assertEqual(self.tabs.where([{'name':'Amazon.in','selected':True}]),'new')


class OpenOrder(unittest.TestCase):
    """What open "…" tries first, read from the worker (it needs a live desktop to run)."""
    def body(self):
        source=(ROOT/'desktop/worker.py').read_text(encoding='utf-8')
        start=source.index('async def open_smart');return source[start:source.index('async def switch_to_tab')]

    def test_a_site_tab_then_the_plans_tab_then_a_new_tab(self):
        body=self.body()
        self.assertLess(body.index('switch_to_tab('),body.index('in_plan_tab('))
        self.assertLess(body.index('in_plan_tab('),body.index('open_target(target)'))
        self.assertLess(body.index('browser_tab_ids()'),body.index('open_target(target)'))
        self.assertLess(body.index('open_target(target)'),body.index('remember_plan_tab('))

    def test_an_open_store_app_is_switched_to_not_launched_again(self):
        body=self.body()
        store=body.index('in WINDOWS_APPS')
        self.assertLess(store,body.index('if scheme or known'),'Calculator, Camera… are looked for before their URI starts another')

    def test_plans_tell_the_worker_who_they_are(self):
        source=(ROOT/'desktop/starfall.py').read_text(encoding='utf-8')
        self.assertIn("plan_id=self.plan.get('id')",source)
        self.assertIn("PLAN_TABS.begin(req.get('plan_id'))",(ROOT/'desktop/worker.py').read_text(encoding='utf-8'))


class KnowledgeSaysTheSame(unittest.TestCase):
    def test_playbook_and_flows_keep_a_plan_in_one_tab(self):
        playbook=(ROOT/'desktop/knowledge/windows_playbook.md').read_text(encoding='utf-8')
        flows=(ROOT/'desktop/knowledge/flows.md').read_text(encoding='utf-8')
        self.assertIn('One tab per plan',playbook)
        self.assertIn('opened for this task',playbook)
        self.assertIn('Compare a price on two sites',flows)
        for text in (playbook,flows):self.assertLessEqual(len(text),12000)  # the worker reads the first 12000 characters


if __name__=='__main__':
    unittest.main()
