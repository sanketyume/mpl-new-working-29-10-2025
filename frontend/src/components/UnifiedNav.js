import React, { useState } from 'react';
import { useNavigate, useLocation } from 'react-router-dom';
import { Menu, X, ChevronDown, ChevronRight, LogOut } from 'lucide-react';
import { navigationConfig, getFilteredNavigation } from '../config/navigationConfig';

const MobileNav = ({ user, logout }) => {
  const [isOpen, setIsOpen] = useState(false);
  const [expandedSections, setExpandedSections] = useState({});
  const navigate = useNavigate();
  const location = useLocation();

  // Initialize expanded sections based on defaultExpanded
  React.useEffect(() => {
    const initialExpanded = {};
    navigationConfig.forEach(section => {
      initialExpanded[section.id] = section.defaultExpanded || false;
    });
    setExpandedSections(initialExpanded);
  }, []);

  const toggleMenu = () => setIsOpen(!isOpen);

  const toggleSection = (sectionId) => {
    setExpandedSections(prev => ({
      ...prev,
      [sectionId]: !prev[sectionId]
    }));
  };

  const handleNavigation = (path) => {
    navigate(path);
    setIsOpen(false);
  };

  const handleLogout = () => {
    logout();
    setIsOpen(false);
  };

  const filteredNav = getFilteredNavigation(navigationConfig, user?.role);

  const isActive = (path) => location.pathname === path;

  return (
    <>
      {/* Mobile Header */}
      <div className="mobile-nav-header">
        <div className="mobile-nav-brand">
          <div className="mobile-nav-brand-icon">
            <svg width="24" height="24" viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg">
              <rect x="3" y="3" width="18" height="18" rx="2" stroke="currentColor" strokeWidth="2"/>
              <path d="M12 7V17M7 12H17" stroke="currentColor" strokeWidth="2" strokeLinecap="round"/>
            </svg>
          </div>
          <span>Coil Packing</span>
        </div>
        <button onClick={toggleMenu} className="mobile-menu-toggle" aria-label="Toggle menu">
          {isOpen ? <X size={24} /> : <Menu size={24} />}
        </button>
      </div>

      {/* Mobile Menu Overlay */}
      {isOpen && (
        <div className="mobile-nav-overlay" onClick={toggleMenu}>
          <div className="mobile-nav-menu" onClick={(e) => e.stopPropagation()}>
            {/* User Info */}
            <div className="mobile-nav-user">
              <div className="mobile-nav-avatar">
                {user?.full_name?.charAt(0) || 'U'}
              </div>
              <div>
                <div className="mobile-nav-user-name">{user?.full_name}</div>
                <div className="mobile-nav-user-role">{user?.role}</div>
              </div>
            </div>

            {/* Navigation Sections */}
            <nav className="mobile-nav-links">
              {filteredNav.map(section => (
                <div key={section.id} className="mobile-nav-section">
                  {/* Section Header */}
                  {section.collapsible ? (
                    <button 
                      onClick={() => toggleSection(section.id)} 
                      className="mobile-nav-section-header"
                    >
                      <div className="mobile-nav-section-title">
                        <section.icon size={18} />
                        <span>{section.title}</span>
                      </div>
                      {expandedSections[section.id] ? 
                        <ChevronDown size={18} /> : 
                        <ChevronRight size={18} />
                      }
                    </button>
                  ) : (
                    <div className="mobile-nav-section-header-static">
                      <section.icon size={18} />
                      <span>{section.title}</span>
                    </div>
                  )}
                  
                  {/* Section Items */}
                  {(!section.collapsible || expandedSections[section.id]) && (
                    <div className="mobile-nav-section-content">
                      {section.items.map(item => (
                        <button
                          key={item.id}
                          onClick={() => handleNavigation(item.path)}
                          className={`mobile-nav-link ${isActive(item.path) ? 'active' : ''}`}
                        >
                          <item.icon size={20} />
                          <span>{item.label}</span>
                        </button>
                      ))}
                    </div>
                  )}
                </div>
              ))}
            </nav>

            {/* Logout Button */}
            <button onClick={handleLogout} className="mobile-nav-logout">
              <LogOut size={20} />
              <span>Logout</span>
            </button>
          </div>
        </div>
      )}
    </>
  );
};

export default MobileNav;
