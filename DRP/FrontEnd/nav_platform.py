from .navigation import NavItem, register_api_urls, register_nav

register_api_urls({
    'platform_orgs': 'platform-organizations-api-list',
    'platform_modules': 'platform-modules-api-list',
    'platform_summary': 'platform-summary-api-list',
    'platform_pricing': 'platform-pricing-api-list',
})

# module_key 'platform' keeps these out of every customer's sidebar.
register_nav(NavItem(
    key='platform-organizations', label='Organizations', url_name='platform-orgs-list', icon='building',
    extra_paths=('/platform/organization-form/',), module_key='platform', open_by_default=True,
    group='Platform', group_icon='building', group_order=50, order=10,
))
register_nav(NavItem(
    key='platform-price-calculator', label='Price calculator', url_name='platform-price-calculator-list', icon='wallet',
    module_key='platform', open_by_default=True, group='Platform', group_icon='building', group_order=50, order=20,
))
register_nav(NavItem(
    key='platform-pricing', label='Price list', url_name='platform-pricing-list', icon='tag',
    module_key='platform', open_by_default=True, group='Platform', group_icon='building', group_order=50, order=30,
))
